"""Public extraction modes. Internal branches are not standalone tasks."""

from app.utils.exceptions import UserFacingException


class UnsupportedPatternType(UserFacingException):
    def __init__(self):
        super().__init__("该提花模式已停用或不受支持，请刷新后重新选择。")


def normalize_pattern_type(value: str | None) -> str:
    mode = (value or "general").strip().lower().replace("-", "_")
    if mode == "general":
        return "general_1"
    if mode == "t2":
        return "combined_t2"
    if mode in {"general_1", "combined", "combined_t2", "denim"}:
        return mode
    raise UnsupportedPatternType()
