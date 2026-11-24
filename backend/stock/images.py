from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from rest_framework.exceptions import ValidationError

MAX_SIDE = 800
# Une photo de téléphone fait ~12-50 Mpx. Au-delà, le décodage coûterait des
# centaines de Mo de mémoire pour un fichier de quelques Mo (« bombe » d'image).
MAX_PIXELS = 60_000_000
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def normalize_product_image(upload):
    """Redimensionne (800 px max), corrige l'orientation et ré-encode en WebP.

    Le ré-encodage supprime les métadonnées (EXIF, GPS…) et tout contenu
    qui ne serait pas une image.
    """
    upload.seek(0)
    try:
        img = Image.open(upload)  # ne lit que l'en-tête : la taille est connue sans décoder
    except Image.DecompressionBombError:
        img = None
    if img is None or img.width * img.height > MAX_PIXELS:
        raise ValidationError({"image": "Image trop grande : 60 mégapixels maximum."})
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    out = BytesIO()
    img.save(out, "WEBP", quality=85)
    return ContentFile(out.getvalue())
