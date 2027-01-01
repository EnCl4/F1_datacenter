"""What the recorder window shows while it closes (feature 009, design 5.2 and 5.3): the
question which drives to keep, and the short screens before and after it.

``px`` turns a size in pixels at 100 % display scale into the pixels of this display.
"""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from datetime import datetime

from rdc.models import GAME_ASSETTO_CORSA, GAME_NAMES

BG = "#15161a"
FG = "#e8e8ea"
DIM = "#8b8d98"
GREEN = "#3ecf8e"
AMBER = "#e8b339"
RED = "#e5484d"
BLUE = "#5b9dd9"
PANEL = "#2b2e36"
KEEP_ON = "#1f6f4d"
DELETE_ON = "#a52b30"
"""Behind the chosen "Keep" and "Delete": FG on each has a contrast of at least 4.5:1."""

FONT = "Segoe UI"
ROWS_SHOWN = 6

KEEP, DELETE = "keep", "delete"

LOCKED = {
    "starred": "Marked to be kept permanently",
    "earlier_part": "Part of it was recorded before this window opened. "
    "You can delete it in the library",
}


def ringed(parent: tk.Misc, kind: type, **options) -> tk.Widget:
    """A flat button or choice inside a frame that shows where the keyboard focus is (Tk's
    own focus ring isn't visible on Windows buttons). ``.master`` is that frame."""
    ring = tk.Frame(parent, bg=parent["bg"], padx=2, pady=2)
    options = {
        "bg": PANEL,
        "fg": FG,
        "activebackground": "#3a3e48",
        "activeforeground": FG,
        "relief": "flat",
        "borderwidth": 0,
        "highlightthickness": 0,
        "font": (FONT, 11),
        **options,
    }
    widget = kind(ring, **options)
    widget.pack(fill="both")
    widget.bind("<FocusIn>", lambda _e: ring.configure(bg=FG), add="+")
    widget.bind("<FocusOut>", lambda _e: ring.configure(bg=parent["bg"]), add="+")
    return widget


def drive_name(drive: dict) -> str:
    """With the game in front, as in the window. F1 23 isn't named there either."""
    name = drive.get("track_name") or "Unknown circuit"
    if drive.get("game") == GAME_ASSETTO_CORSA:
        name = f"{GAME_NAMES[GAME_ASSETTO_CORSA]}, {name}"
    kind = drive.get("session_type_name")
    return f"{name}, {kind}" if kind else name


def start_time(drive: dict) -> str:
    """The time of this PC."""
    try:
        at = datetime.fromisoformat(str(drive["started_at"]).replace("Z", "+00:00"))
        return at.astimezone().strftime("%H:%M")
    except (KeyError, ValueError, OSError):
        return ""


def drive_facts(drive: dict) -> str:
    facts = [start_time(drive)]
    if isinstance(seconds := drive.get("duration_s"), int | float):
        facts.append(f"{max(1, round(seconds / 60))} min")
    if lap := drive.get("last_lap"):
        facts.append(f"last lap {lap}")
    return "   ·   ".join(fact for fact in facts if fact)


def confirm_text(delete: int, keep: int) -> str:
    if not delete:
        return "Keep all"
    if keep:
        return f"Delete {delete}, keep {keep}"
    return f"Delete all {delete}" if delete > 1 else "Delete 1"


class ScrollList(tk.Frame):
    """Rows that scroll with the wheel and the keyboard when they don't all fit."""

    def __init__(self, parent: tk.Misc, px: Callable[[int], int]) -> None:
        super().__init__(parent, bg=BG)
        self.px = px
        self.canvas = tk.Canvas(
            self, bg=BG, highlightthickness=0, borderwidth=0, yscrollincrement=px(24)
        )
        self.bar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.rows = tk.Frame(self.canvas, bg=BG)
        item = self.canvas.create_window(0, 0, window=self.rows, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(item, width=e.width))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.overflows = False
        self._keys: list[str] = []

    def row(self) -> tk.Frame:
        frame = tk.Frame(self.rows, bg=BG)
        frame.pack(fill="x", pady=(0, self.px(2)))
        return frame

    def fit(self, room: int) -> None:
        """Show up to ``ROWS_SHOWN`` rows, fewer if ``room`` pixels don't hold them."""
        self.rows.update_idletasks()
        heights = [r.winfo_reqheight() + self.px(2) for r in self.rows.winfo_children()]
        total = sum(heights)
        shown = max(min(sum(heights[:ROWS_SHOWN]), room), self.px(60))
        height = min(shown, total)
        self.overflows = total > height
        self.canvas.configure(
            width=self.rows.winfo_reqwidth(), height=height, scrollregion=(0, 0, 0, total)
        )
        if self.overflows:
            self.bar.pack(side="right", fill="y", before=self.canvas)
            self._bind()

    def show(self, row: tk.Widget) -> None:
        """Scroll so that ``row`` is in view."""
        if not self.overflows:
            return
        self.update_idletasks()
        total = self.rows.winfo_height()
        top, height = self.canvas.canvasy(0), self.canvas.winfo_height()
        if row.winfo_y() < top:
            self.canvas.yview_moveto(row.winfo_y() / total)
        elif row.winfo_y() + row.winfo_height() > top + height:
            self.canvas.yview_moveto((row.winfo_y() + row.winfo_height() - height) / total)

    def _bind(self) -> None:
        window = self.winfo_toplevel()
        self.bind_all("<MouseWheel>", lambda e: self._scroll(-1 if e.delta > 0 else 1))
        for key, step in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -4), ("<Next>", 4)):
            window.bind(key, lambda _e, step=step: self._scroll(step))
            self._keys.append(key)

    def _scroll(self, step: int) -> None:
        self.canvas.yview_scroll(step, "units")

    def destroy(self) -> None:
        if self._keys:
            self.unbind_all("<MouseWheel>")
            for key in self._keys:
                self.winfo_toplevel().unbind(key)
            self._keys = []
        super().destroy()


class Question(tk.Frame):
    """One row per drive with "Keep" and "Delete", and the button that confirms."""

    def __init__(
        self,
        parent: tk.Misc,
        drives: list[dict],
        unwanted: frozenset[str],
        px: Callable[[int], int],
        on_confirm: Callable[[list[str]], None],
    ) -> None:
        super().__init__(parent, bg=BG, padx=px(16), pady=px(12))
        self.px = px
        self._on_confirm = on_confirm
        self._count = len(drives)
        self.choices: dict[str, tk.StringVar] = {}
        self.buttons: dict[tuple[str, str], tk.Radiobutton] = {}

        tk.Label(
            self, text="Which drives do you want to keep?", font=(FONT, 14, "bold"), bg=BG, fg=FG
        ).pack(pady=(0, px(10)))
        self.list = ScrollList(self, px)
        self.list.pack(fill="x")
        for drive in drives:
            self._row(drive, unwanted)

        # From the bottom, so that a window made smaller cuts the list and not the button.
        self.confirm = ringed(self, tk.Button, command=self.submit, padx=px(18), pady=px(4))
        self.confirm.master.pack(side="bottom", pady=(px(6), 0), before=self.list)
        self.warning = tk.Label(
            self, font=(FONT, 10), bg=BG, fg=AMBER, height=2, wraplength=px(500)
        )
        self.warning.pack(side="bottom", pady=(px(6), 0), before=self.list)
        self.confirm.master.lift()  # the last one for Tab
        self._refresh()

    def _row(self, drive: dict, unwanted: frozenset[str]) -> None:
        px = self.px
        uid = str(drive["session_uid"])
        locked = drive.get("locked")
        row = self.list.row()
        tk.Frame(row, bg=PANEL, height=1).pack(fill="x", side="bottom")

        choices = tk.Frame(row, bg=BG)
        choices.pack(side="right", padx=(px(12), px(4)))
        start = DELETE if uid in unwanted and not locked else KEEP
        var = self.choices[uid] = tk.StringVar(self, value=start)
        for value in (KEEP,) if locked else (KEEP, DELETE):
            button = ringed(
                choices,
                tk.Radiobutton,
                variable=var,
                value=value,
                indicatoron=False,
                offrelief="flat",
                width=8,
                pady=px(2),
                command=lambda uid=uid, value=value: self._chosen(uid, value),
            )
            button.master.pack(side="left")
            button.bind("<FocusIn>", lambda _e, row=row: self.list.show(row), add="+")
            self.buttons[uid, value] = button
        if locked:  # where "Delete" would be, so that "Keep" lines up with the others
            gap = tk.Frame(choices, bg=BG, width=button.master.winfo_reqwidth(), height=1)
            gap.pack(side="left")

        text = tk.Frame(row, bg=BG)
        text.pack(side="left", fill="x", expand=True, padx=px(4), pady=px(3))
        tk.Label(text, text=drive_name(drive), font=(FONT, 11), bg=BG, fg=FG).pack(anchor="w")
        tk.Label(text, text=drive_facts(drive), font=(FONT, 9), bg=BG, fg=DIM).pack(anchor="w")
        if locked:
            tk.Label(
                text,
                text=LOCKED.get(locked, f"Kept: {locked}"),
                font=(FONT, 9),
                bg=BG,
                fg=AMBER,
                justify="left",
                wraplength=px(280),
            ).pack(anchor="w")

    def to_delete(self) -> list[str]:
        return [uid for uid, var in self.choices.items() if var.get() == DELETE]

    def _chosen(self, uid: str, value: str) -> None:
        self._refresh()
        # A click doesn't move the focus: left on the confirm button, Enter would delete.
        self.buttons[uid, value].focus_set()

    def _refresh(self) -> None:
        for (uid, value), button in self.buttons.items():
            chosen = self.choices[uid].get() == value
            colour = (KEEP_ON if value == KEEP else DELETE_ON) if chosen else PANEL
            button.configure(
                text=f"{'●' if chosen else '○'} {value.capitalize()}",
                bg=colour,
                selectcolor=colour,
                activebackground=colour if chosen else "#3a3e48",
            )
        delete = len(self.to_delete())
        self.confirm.configure(text=confirm_text(delete, self._count - delete))
        self.warning.configure(
            text="Deleting can't be undone. Only a note stays in the Month page." if delete else ""
        )

    def fit(self, screen_height: int) -> None:
        self.list.fit(screen_height - self.px(280))

    def focus_first(self) -> None:
        if not self.to_delete():
            self.confirm.focus_set()
        else:
            next(iter(self.buttons.values())).focus_set()

    def submit(self) -> None:
        self._on_confirm(self.to_delete())

    def on_return(self, widget: tk.Misc) -> None:
        """Enter confirms on the button, and elsewhere only when nothing is on "Delete"."""
        if widget is self.confirm or not self.to_delete():
            self.submit()


class Notice(tk.Frame):
    """A title, a line or a list of (drive, reason), and at most one button."""

    def __init__(
        self,
        parent: tk.Misc,
        px: Callable[[int], int],
        title: str,
        line: str = "",
        problems: list[tuple[str, str]] | None = None,
        button: tuple[str, Callable[[], None]] | None = None,
    ) -> None:
        super().__init__(parent, bg=BG, padx=px(16), pady=px(16))
        self.px = px
        tk.Label(self, text=title, font=(FONT, 16, "bold"), bg=BG, fg=FG, wraplength=px(420)).pack(
            pady=(px(20), px(10))
        )
        if line:
            tk.Label(self, text=line, font=(FONT, 11), bg=BG, fg=DIM, wraplength=px(420)).pack()
        self.list: ScrollList | None = None
        self.button: tk.Button | None = None
        if button is not None:
            text, command = button
            self.button = ringed(self, tk.Button, text=text, command=command, padx=px(18))
            self.button.master.pack(side="bottom", pady=(px(14), 0))
        if problems:
            self.list = ScrollList(self, px)
            self.list.pack(fill="x")
            for name, reason in problems:
                row = self.list.row()
                for text, colour, size in ((name, FG, 11), (reason, AMBER, 10)):
                    tk.Label(
                        row,
                        text=text,
                        font=(FONT, size),
                        bg=BG,
                        fg=colour,
                        justify="left",
                        wraplength=px(440),
                    ).pack(anchor="w")

    def fit(self, screen_height: int) -> None:
        if self.list is not None:
            self.list.fit(screen_height - self.px(280))
