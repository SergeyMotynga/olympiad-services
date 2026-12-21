from io import BytesIO
from typing import Literal
from uuid import UUID

import zxingcpp
from PIL import Image
from pydantic import BaseModel, ConfigDict, ValidationError

from olympiad_submissions.services.errors import Invalid


class Sheet(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1]
    set_id: UUID
    sheet_id: UUID
    team_number: int
    format: Literal["standard", "domino"]
    task_id: UUID | None = None
    attempt_number: Literal[1, 2] | None = None
    bonus: Literal["add_2", "add_3", "add_4", "multiply_2", "multiply_3", "multiply_4"] | None = (
        None
    )


def verify_photo(photo: bytes, qr: str, manual: bool = False) -> tuple[Sheet, str]:
    try:
        sheet = Sheet.model_validate_json(qr)
        with Image.open(BytesIO(photo), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 16_000_000 or getattr(image, "n_frames", 1) != 1:
                raise Invalid("Нужно одно изображение до 16 Мп.")
            media_type = "image/jpeg" if image.format == "JPEG" else "image/png"
            image.load()
            codes = zxingcpp.read_barcodes(
                image.convert("L"), formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode)
            )
    except (
        ValidationError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        SyntaxError,
        RuntimeError,
    ) as exc:
        raise Invalid("Не удалось прочитать фото или QR.") from exc
    if manual and not codes:
        return sheet, media_type
    if len(codes) != 1 or codes[0].text != qr:
        raise Invalid("На фото должен быть один QR, совпадающий с отправленным.")
    return sheet, media_type
