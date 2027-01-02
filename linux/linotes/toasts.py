"""A hint at the bottom of the window (card da69e167)."""
from gi.repository import Adw, Gtk, Pango


def hint(text, seconds=3, button=None, act=None):
    """Plain text that wraps. Adw.Toast alone reads „&“ or <…> as markup and stays empty then – a note called „Müller & Söhne“ is enough –
    and it cuts off what does not fit on one line. The overlay gives a toast the height of one line, so the label asks for its own."""
    label = Gtk.Label(label=str(text), wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, natural_wrap_mode=Gtk.NaturalWrapMode.NONE, xalign=0,
                      css_classes=["heading"])

    def room(shown, _clock):
        needs = shown.get_layout().get_pixel_size()[1]
        if shown.get_width() > 0 and needs != shown.get_size_request()[1]:
            shown.set_size_request(-1, needs)
        return True
    label.add_tick_callback(room)
    toast = Adw.Toast(custom_title=label, timeout=seconds)
    if button:
        toast.set_button_label(button)
        toast.connect("button-clicked", lambda _toast: act())
    return toast
