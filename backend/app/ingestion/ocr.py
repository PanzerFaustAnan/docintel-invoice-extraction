"""OCR for scanned pages and photos: clean the image first, then read it with Tesseract."""
import cv2
import numpy as np
import pytesseract


def preprocess(image: np.ndarray) -> np.ndarray:
    """Make a poor-quality scan easier to read: grayscale, enlarge, denoise, binarize, deskew."""
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if image.ndim == 3 else image

    # Small images: Tesseract reads text best at roughly 30 px letter height
    if gray.shape[1] < 1500:
        scale = 1500 / gray.shape[1]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    gray = cv2.medianBlur(gray, 3)  # removes salt-and-pepper noise
    # Otsu picks the black/white threshold automatically from the image histogram
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return deskew(binary)


def deskew(binary: np.ndarray) -> np.ndarray:
    """Rotate a slightly tilted scan back to horizontal."""
    ys, xs = np.where(binary < 128)                    # positions of dark (text) pixels
    coords = np.column_stack((xs, ys))
    if len(coords) < 100:
        return binary
    angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
    # OpenCV returns angles in different ranges depending on the version; bring to [-45, 45]
    if angle > 45:
        angle -= 90
    elif angle < -45:
        angle += 90
    if abs(angle) < 0.5 or abs(angle) > 15:  # nothing to fix, or not a simple tilt
        return binary
    h, w = binary.shape
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(binary, matrix, (w, h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=255)


def ocr_image(image: np.ndarray) -> tuple[str, float]:
    """Return (text, mean word confidence 0-100)."""
    clean = preprocess(image)
    data = pytesseract.image_to_data(clean, config="--psm 6", output_type=pytesseract.Output.DICT)

    lines: dict[tuple, list[str]] = {}
    confidences = []
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        conf = float(data["conf"][i])
        if conf >= 0:
            confidences.append(conf)

    text = "\n".join(" ".join(words) for _, words in sorted(lines.items()))
    confidence = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
    return text, confidence
