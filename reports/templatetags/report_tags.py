from django import template

from reports.builders import display

register = template.Library()


@register.filter
def report_cells(row, report):
    return report.cells(row)


@register.simple_tag
def report_value(value, column):
    """Cell text for the HTML preview (₹ for money; autoescaped by the template engine)."""
    if isinstance(value, str) and column.numeric:
        return value  # the "Total" label
    return display(value, column.kind, currency=True)
