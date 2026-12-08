"""Doctor data sources (Excel GP and SQLite Specialist)."""

from app.sources.db_specialist_source import DbSpecialistSource
from app.sources.excel_gp_source import ExcelGpSource

__all__ = ["ExcelGpSource", "DbSpecialistSource"]
