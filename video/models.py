from pydantic import BaseModel, model_validator
from typing import Literal, Optional

from config import ALLOWED_FORMATS, QUALITY_BY_PLAN, CLIP_DURATION_BY_FORMAT

class ProcessRequest(BaseModel):
    job_id: Optional[str] = None
    youtube_url: Optional[str] = None

class SubtitleConfig(BaseModel):
    font_size:        int  = 82
    font_color:       str  = "#FFFFFF"
    stroke_color:     str  = "#000000"
    stroke_width:     int  = 3
    position:         str  = "bottom"
    style:            str  = "word"
    background:       bool = True
    background_color: str  = "#00000080"
    font_family:      str  = "Lilita One"
    margin_bottom:    int  = 220

class ExportRequest(BaseModel):
    job_id:          str
    short_index:     int
    subtitle_config: Optional[SubtitleConfig] = None
    with_subtitles:  bool = True

class PreferencesRequest(BaseModel):
    processing_mode: Literal["manual", "ai"]
    output_format: str
    video_quality: int
    duration_min: int
    duration_max: int

    @model_validator(mode="after")
    def validate_format_and_duration(self):
        if self.output_format not in ALLOWED_FORMATS:
            raise ValueError(f"Formato {self.output_format} não é suportado.")

        options = CLIP_DURATION_BY_FORMAT[self.output_format]
        valid = any(
            o["min"] == self.duration_min and o["max"] == self.duration_max
            for o in options
        )
        if not valid:
            raise ValueError("Duração de clipe inválida para esse formato.")

        return self