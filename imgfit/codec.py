"""Local static-image conversion; batch rules and output policy live separately."""
from dataclasses import dataclass
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import struct
from contextlib import contextmanager

from PIL import Image, ImageCms, ImageOps, PngImagePlugin
from pillow_heif import register_heif_opener

from .presets import PRESETS

register_heif_opener()
INPUT = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".heic": "HEIF"}
OUTPUT = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP"}
HEIC_BRANDS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs"}
HEIC_SEQUENCES = {b"hevc", b"hevx", b"hevm", b"hevs", b"msf1"}


def _error(reason, detail):
    return ValueError(f"{reason}: {detail}")


def _fit(size, width=None, height=None):
    w, h = size
    width, height = min(w, width or w), min(h, height or h)
    if width * h <= height * w:
        return width, max(1, (2 * h * width + w) // (2 * w))
    return max(1, (2 * w * height + h) // (2 * h)), height


def _metadata(image, fmt, size):
    """Build explicit save arguments; reject metadata that cannot be represented."""
    exif = image.getexif()
    exif.pop(274, None)
    for tags, widths in ((exif, (256, 257)), (exif.get_ifd(34665), (40962, 40963))):
        for tag, value in zip(widths, size):
            if tag in tags:
                tags[tag] = value
    # Storage/thumbnail offsets from the original file must not be retained.
    for tag in (273, 279, 324, 325, 513, 514):
        exif.pop(tag, None)
    kwargs = {"exif": exif.tobytes()} if exif else {}
    png = PngImagePlugin.PngInfo()
    text = dict(getattr(image, "text", {}))
    xmp = image.info.get("xmp", image.info.get("XML:com.adobe.xmp"))
    if xmp is None and image.format == "HEIF":
        xmp = next((item.get("data") for item in image.info.get("metadata", [])
                    if item.get("content_type") in (b"application/rdf+xml", "application/rdf+xml")), None)
    text.pop("XML:com.adobe.xmp", None)
    xmp = xmp.encode("utf-8") if isinstance(xmp, str) else xmp
    app = getattr(image, "applist", [])
    if any(name == "APP1" and data.startswith(b"http://ns.adobe.com/xmp/extension/\0")
           for name, data in app):
        raise _error("metadata_error", "extended XMP is not supported")
    if xmp and re.search(rb'(?:Orientation|PixelXDimension|PixelYDimension|ImageWidth|ImageLength)\s*(?:=|>)', xmp):
        raise _error("metadata_error", "XMP contains geometry that cannot be safely rewritten")
    if xmp:
        if fmt == "png":
            png.add_itxt("XML:com.adobe.xmp", xmp.decode("utf-8"))
        else:
            kwargs["xmp"] = xmp
    if text:
        if fmt != "png" or any(k.lower().startswith("raw profile") for k in text):
            raise _error("metadata_error", "destination cannot retain source text/profile fields")
        for key, value in text.items():
            if isinstance(value, PngImagePlugin.iTXt):
                png.add_itxt(key, str(value), lang=value.lang, tkey=value.tkey)
            else:
                png.add_text(key, value)
    if fmt == "png" and (text or xmp):
        kwargs["pnginfo"] = png
    if image.info.get("comment"):
        if fmt != "jpg":
            raise _error("metadata_error", "destination cannot retain the source comment")
        kwargs["comment"] = image.info["comment"]
    # Photoshop APP13 carries JPEG IPTC. Preserve the raw segment in JPEG only.
    app13 = [d for name, d in app if name == "APP13"]
    if app13 and fmt != "jpg":
        raise _error("metadata_error", "destination cannot retain JPEG APP13/IPTC")
    return kwargs, app13


def _pixels(image, fmt):
    image = ImageOps.exif_transpose(image)
    alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    icc = image.info.get("icc_profile")
    if image.mode == "CMYK":
        if icc:
            try:
                profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
                image = ImageCms.profileToProfile(image, BytesIO(icc), profile, outputMode="RGB")
                icc = profile.tobytes()
            except (OSError, ValueError, ImageCms.PyCMSError) as error:
                raise _error("color_profile_error", "could not convert embedded CMYK profile") from error
        else:
            image = image.convert("RGB")
    elif image.mode in ("1", "L", "LA", "I", "I;16", "I;16B", "I;16L"):
        if image.mode.startswith("I;16"):
            image = image.convert("I").point(lambda x: x / 257).convert("L")
        if image.mode == "I":
            image = image.convert("L")
        if icc:
            try:
                profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB"))
                channel = ImageCms.profileToProfile(image.convert("L"), BytesIO(icc), profile,
                                                    outputMode="RGB")
                if alpha:
                    channel.putalpha(image.convert("RGBA").getchannel("A"))
                image, icc = channel, profile.tobytes()
            except (OSError, ValueError, ImageCms.PyCMSError) as error:
                raise _error("color_profile_error", "could not convert embedded grayscale profile") from error
    image = image.convert("RGBA" if alpha else "RGB")
    if fmt == "jpg" and alpha:
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.getchannel("A"))
        image = background
    # Encoder plugins must never find automatically inherited privacy fields.
    image.info.clear()
    return image, icc


@dataclass
class PreparedImage:
    image: Image.Image
    format: str
    quality: int
    save_options: dict
    app13: list

    def encode(self, quality=None):
        options = self.save_options.copy()
        if self.format != "png":
            q = self.quality if quality is None else quality
            if isinstance(q, bool) or not isinstance(q, int) or not 1 <= q <= 100:
                raise _error("encode_error", "quality must be an integer between 1 and 100")
            options["quality"] = q
        buf = BytesIO()
        try:
            self.image.save(buf, format=OUTPUT[self.format], **options)
        except (OSError, ValueError, TypeError, OverflowError) as error:
            raise _error("metadata_error" if self.app13 or "exif" in options or "xmp" in options
                         else "encode_error", str(error)) from error
        data = buf.getvalue()
        if self.app13:
            segments = b"".join(b"\xff\xed" + struct.pack(">H", len(d) + 2) + d for d in self.app13)
            data = data[:2] + segments + data[2:]
        return data

    def close(self):
        self.image.close()


@contextmanager
def prepare(source, options):
    """Prepare once; yield an encoder reusable at multiple quality settings."""
    path = Path(source)
    expected = INPUT.get(path.suffix.lower())
    if not expected:
        raise _error("format_mismatch", "unsupported source extension")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise _error("decode_error", "input is not a regular file")
        header = stream.read(256)
        stream.seek(0)
        brands = set()
        if len(header) >= 16 and header[4:8] == b"ftyp":
            end = int.from_bytes(header[:4], "big")
            brands = {header[i:i+4] for i in range(8, min(end, len(header))-3, 4) if i != 12}
        try:
            image = Image.open(stream)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise _error("decode_error", "unreadable or invalid image") from error
        with image:
            if image.format != expected or (expected == "HEIF" and not brands & HEIC_BRANDS):
                raise _error("format_mismatch", f"decoded format {image.format} does not match {path.suffix}")
            try:
                if getattr(image, "n_frames", 1) != 1 or brands & HEIC_SEQUENCES:
                    raise _error("animated_image", "multi-frame inputs are not supported")
                image.load()
            except (OSError, SyntaxError, EOFError) as error:
                raise _error("decode_error", "could not fully decode the image") from error
            try:
                result, icc = _pixels(image, options.format)
            except (OSError, SyntaxError, TypeError, OverflowError) as error:
                raise _error("decode_error", "invalid image orientation or pixels") from error
            try:
                frame = PRESETS[options.preset][:2] if options.preset else None
                size = _fit(result.size, *(frame or (options.max_width, options.max_height)))
                if result.size != size:
                    smaller = result.resize(size, Image.Resampling.LANCZOS)
                    result.close()
                    result = smaller
                if frame:
                    canvas = Image.new("RGB", frame, "white")
                    canvas.paste(result, tuple((edge-pixels)//2 for edge, pixels in zip(frame, size)))
                    result.close()
                    result = canvas
                try:
                    kwargs, app13 = (_metadata(image, options.format, result.size)
                                     if options.metadata == "keep" else ({}, []))
                except (OSError, SyntaxError, TypeError, OverflowError, UnicodeError) as error:
                    raise _error("metadata_error", "cannot read or preserve source metadata") from error
                if icc:
                    kwargs["icc_profile"] = icc
                yield PreparedImage(result, options.format, options.quality, kwargs, app13)
            finally:
                result.close()


def encode(source, options):
    """Encode one image as bytes without writing files or applying Free batch limits."""
    with prepare(source, options) as image:
        return image.encode()
