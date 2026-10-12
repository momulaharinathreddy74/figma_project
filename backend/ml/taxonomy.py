"""The label sets the ML classifier is trained on.

LABELS mirror classifier.CRITERIA (the Jev label set) so a trained model can later stand in for Jev
without changing anything downstream.  STRUCTURES mirror classifier.STRUCTURE_CRITERIA.  To add a
label, add it here, then label some examples of it; nothing else needs to change.

Coverage of the company guide: its regions are KPI / chart / comments / header / table, and its widget types are
column2d, bar2d, msColumn2d, msBar2d, line, msLine, pie2d, doughnut2d, msCombi2d, table, comment, image.
  kpi_card, kpi_strip -> KPI tile      header -> header tile      table -> table
  bar_chart -> column2d / bar2d (and the ms* variants: series count is a feature, not a label)
  line_chart -> line / msLine     donut_chart -> doughnut2d    pie_chart -> pie2d
  combo_chart -> msCombi2d        text_block -> comment        image -> image
filter_bar, search_bar, pagination and badge have no region or widget type in the guide: they are the controls
around a table or chart, kept as labels so they are not mistaken for a table, a header or "other".  The
generator leaves filter_bar / search_bar / pagination out of the tiles as page chrome (generator/build_page.py).
"""

LABELS = [
    "kpi_card",         # one headline metric with a label and usually a trend
    "kpi_strip",        # several metrics side by side in one card
    "chart",            # a chart of unknown type: what a 4-class model (kpi_card / chart / table / other) says
    "line_chart",       # plotted trend / area
    "bar_chart",        # bars encoding values on an axis
    "table",            # header row + rows with three or more values
    "ranked_list",      # rows with only a label and one value
    "sidebar_nav",      # tall menu column
    "donut_chart",      # ring / gauge (doughnut2d)
    "pie_chart",        # full pie (pie2d); the generator draws it as a donut for now
    "combo_chart",      # bars + a line on one axis (msCombi2d)
    "header",           # top bar of the page
    "progress_widget",  # progress / goal bars with labels
    "activity_feed",    # timestamped events
    "task_list",        # to-do / checklist / board
    "calendar",         # date grid / schedule
    "map",              # geographic map
    "text_block",       # insights / comments / free text panel (the guide's "comment" tile)
    "image",            # static picture: photo, illustration, banner image with no data
    "filter_bar",       # dropdowns, date pickers, tabs and buttons that filter a table or chart
    "search_bar",       # a search input (with its few buttons)
    "pagination",       # page numbers / previous-next / "show 10 results" under a table
    "badge",            # small pill with one word or count (status, category, delta)
    "profile_card",     # one person / account
    "quick_actions",    # shortcut buttons / tiles
    "promo_card",       # banner / call to action
    "other",            # logo, avatar, icon, button group, anything that is not a data widget
]

STRUCTURES = [
    "single_widget",     # one self-contained dashboard widget
    "layout_container",  # wrapper holding two or more separate widgets
    "widget_part",       # fragment of a widget (title row, legend, axis labels, filter bar ...)
]
