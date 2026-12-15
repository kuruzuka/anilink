from django import forms


class StyledFormMixin:
    """Give every form field the design system's CSS class."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()

    def apply_styles(self):
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                continue
            css_class = "input-file" if isinstance(widget, forms.FileInput) else "input"
            existing = widget.attrs.get("class", "")
            if css_class not in existing.split():
                widget.attrs["class"] = f"{existing} {css_class}".strip()
