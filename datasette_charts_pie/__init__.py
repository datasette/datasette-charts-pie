# Importing datasette_charts first registers its register_chart_types hookspec
import datasette_charts  # noqa: F401
from datasette import hookimpl

from .base import PLUGIN_NAME, configured
from .pie import DonutChart, PieChart
from .rose import RoseChart
from .sunburst import SunburstChart

CHART_TYPES = [PieChart, DonutChart, SunburstChart, RoseChart]

__all__ = ["CHART_TYPES", "DonutChart", "PieChart", "RoseChart", "SunburstChart"]


@hookimpl
def register_chart_types(datasette):
    config = datasette.plugin_config(PLUGIN_NAME) or {}
    suggest = bool(config.get("suggest", True))
    return [configured(cls, suggest) for cls in CHART_TYPES]
