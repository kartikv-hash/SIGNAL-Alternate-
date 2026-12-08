"""Chart styling for every SIGNAL tab: dark, readable axes, labels and legends.

Streamlit's default chart theme ("streamlit") repaints Plotly charts on top of the
colours each module sets, which left axis labels and legends pale grey. apply()
turns that theme off for every st.plotly_chart call and applies one Sunstripe
template, so all charts in all tabs get dark text with no per-chart changes.

Call signal_charts.apply() once near the top of app.py. Keep this file beside app.py.
"""

INK = "#111827"      # near-black text
GRID = "#E5E0DA"     # light grid lines
AXIS = "#4B5563"     # axis lines and ticks
FONT = "Inter, Segoe UI, Arial, sans-serif"


def _template():
    import plotly.graph_objects as go
    import plotly.io as pio

    t = go.layout.Template(pio.templates["plotly_white"])
    axis = dict(color=INK, tickfont=dict(color=INK, size=12), title=dict(font=dict(color=INK, size=13)),
                linecolor=AXIS, showline=True, ticks="outside", tickcolor=AXIS, gridcolor=GRID, zerolinecolor=GRID)
    t.layout.update(font=dict(color=INK, family=FONT, size=12),
                    title=dict(font=dict(color=INK, size=15)),
                    legend=dict(font=dict(color=INK, size=12), title=dict(font=dict(color=INK, size=12)),
                                bgcolor="rgba(255,255,255,0.85)"),
                    paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
                    xaxis=axis, yaxis=axis,
                    coloraxis=dict(colorbar=dict(tickfont=dict(color=INK), title=dict(font=dict(color=INK)))),
                    hoverlabel=dict(font=dict(color=INK), bgcolor="#FFFFFF", bordercolor=AXIS))
    return t


def darken(fig):
    """Force dark text on a Plotly figure (titles, axes, ticks, legend, colour bars, annotations)."""
    try:
        fig.update_layout(font_color=INK, title_font_color=INK, legend_font_color=INK, legend_title_font_color=INK,
                          hoverlabel=dict(font_color=INK))
        fig.update_xaxes(color=INK, tickfont_color=INK, title_font_color=INK, linecolor=AXIS, tickcolor=AXIS)
        fig.update_yaxes(color=INK, tickfont_color=INK, title_font_color=INK, linecolor=AXIS, tickcolor=AXIS)
        if fig.layout.legend.bgcolor in (None, "rgba(0,0,0,0)"):
            fig.update_layout(legend_bgcolor="rgba(255,255,255,0.85)")
        fig.for_each_annotation(lambda a: a.update(font_color=INK) if a.font.color is None else None)
        for tr in fig.data:
            cb = getattr(tr, "colorbar", None)
            if cb is not None:
                cb.tickfont.color = INK
                cb.title.font.color = INK
    except Exception:
        pass
    return fig


def apply():
    import streamlit as st

    if getattr(st.plotly_chart, "_sunstripe", False):
        return
    try:
        import plotly.io as pio
        pio.templates["sunstripe"] = _template()
        pio.templates.default = "sunstripe"
    except Exception:
        pass
    try:
        import matplotlib as mpl
        mpl.rcParams.update({"text.color": INK, "axes.labelcolor": INK, "axes.edgecolor": AXIS,
                             "xtick.color": INK, "ytick.color": INK, "axes.titlecolor": INK,
                             "legend.labelcolor": INK})
    except Exception:
        pass

    original = st.plotly_chart

    def plotly_chart(figure_or_data, *args, **kwargs):
        kwargs.setdefault("theme", None)   # stop Streamlit repainting the chart in pale colours
        darken(figure_or_data)
        return original(figure_or_data, *args, **kwargs)

    plotly_chart._sunstripe = True
    st.plotly_chart = plotly_chart
