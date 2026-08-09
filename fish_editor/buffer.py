"""Pure Fish editor model. It deliberately contains no terminal-specific code."""

from __future__ import annotations

from dataclasses import dataclass
import unicodedata


@dataclass(frozen=True)
class Position:
    line: int
    column: int


class EditorBuffer:
    def __init__(self, text: str = "", wrap_width: int = 80) -> None:
        self.lines = text.split("\n")
        self.cursor = Position(0, 0)
        self.anchor: Position | None = None
        self.clipboard = ""
        self.wrap_width = max(1, wrap_width)
        self.preferred_visual_column: int | None = None
        self.dirty = False

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def offset(self, position: Position | None = None) -> int:
        p = position or self.cursor
        return sum(len(line) + 1 for line in self.lines[: p.line]) + p.column

    def position(self, offset: int) -> Position:
        offset = max(0, min(offset, len(self.text)))
        for number, line in enumerate(self.lines):
            if offset <= len(line):
                return Position(number, offset)
            offset -= len(line) + 1
        return Position(len(self.lines) - 1, len(self.lines[-1]))

    def selection_offsets(self) -> tuple[int, int] | None:
        if self.anchor is None or self.anchor == self.cursor:
            return None
        a, b = self.offset(self.anchor), self.offset()
        return (min(a, b), max(a, b))

    def selected_text(self) -> str:
        bounds = self.selection_offsets()
        return "" if bounds is None else self.text[bounds[0] : bounds[1]]

    def _prepare_move(self, selecting: bool) -> None:
        if selecting and self.anchor is None:
            self.anchor = self.cursor
        elif not selecting:
            self.anchor = None

    def _finish_horizontal_move(self) -> None:
        self.preferred_visual_column = None

    def left(self, selecting: bool = False, word: bool = False) -> None:
        bounds = self.selection_offsets()
        if not selecting and bounds is not None:
            self.cursor = self.position(bounds[0])
            self.anchor = None
            self._finish_horizontal_move()
            return
        self._prepare_move(selecting)
        off = self.offset()
        if word:
            text = self.text
            while off > 0 and text[off - 1].isspace(): off -= 1
            while off > 0 and not text[off - 1].isspace(): off -= 1
        else:
            off = max(0, off - 1)
        self.cursor = self.position(off)
        self._finish_horizontal_move()

    def right(self, selecting: bool = False, word: bool = False) -> None:
        bounds = self.selection_offsets()
        if not selecting and bounds is not None:
            self.cursor = self.position(bounds[1])
            self.anchor = None
            self._finish_horizontal_move()
            return
        self._prepare_move(selecting)
        off, text = self.offset(), self.text
        if word:
            while off < len(text) and not text[off].isspace(): off += 1
            while off < len(text) and text[off].isspace(): off += 1
        else:
            off = min(len(text), off + 1)
        self.cursor = self.position(off)
        self._finish_horizontal_move()

    def home(self, selecting: bool = False, document: bool = False) -> None:
        self._prepare_move(selecting)
        self.cursor = Position(0, 0) if document else Position(self.cursor.line, 0)
        self._finish_horizontal_move()

    def end(self, selecting: bool = False, document: bool = False) -> None:
        self._prepare_move(selecting)
        if document:
            last = len(self.lines) - 1
            self.cursor = Position(last, len(self.lines[last]))
        else:
            self.cursor = Position(self.cursor.line, len(self.lines[self.cursor.line]))
        self._finish_horizontal_move()

    def visual_rows(self) -> list[tuple[int, int, int]]:
        rows: list[tuple[int, int, int]] = []
        for line_number, line in enumerate(self.lines):
            if not line:
                rows.append((line_number, 0, 0))
            else:
                start = 0
                while start < len(line):
                    hard_end = min(len(line), start + self.wrap_width)
                    end = hard_end
                    if hard_end < len(line):
                        # Prefer a whitespace boundary, as graphical code
                        # editors do. Include the whitespace in this row so
                        # every source character retains a caret position.
                        candidates = [
                            index + 1
                            for index in range(start, hard_end)
                            if line[index].isspace()
                        ]
                        if candidates:
                            end = candidates[-1]
                    rows.append((line_number, start, end))
                    start = end
        return rows

    def _current_visual_index(self, rows: list[tuple[int, int, int]]) -> int:
        current = 0
        for i, (line, start, end) in enumerate(rows):
            if line == self.cursor.line and start <= self.cursor.column <= end:
                current = i
                # At a shared wrap boundary, a retained vertical column means
                # the caret arrived at the start of the following visual row.
                if (
                    self.preferred_visual_column is not None
                    and self.cursor.column == end
                    and i + 1 < len(rows)
                    and rows[i + 1][0] == line
                    and rows[i + 1][1] == end
                ):
                    current = i + 1
                break
        return current

    def current_visual_row(self) -> tuple[int, int, int]:
        rows = self.visual_rows()
        return rows[self._current_visual_index(rows)]

    def vertical(self, delta: int, selecting: bool = False) -> tuple[int, int, int]:
        self._prepare_move(selecting)
        rows = self.visual_rows()
        current = self._current_visual_index(rows)
        _, start, _ = rows[current]
        visual_column = self.preferred_visual_column
        if visual_column is None:
            visual_column = self.cursor.column - start
            self.preferred_visual_column = visual_column
        target = max(0, min(len(rows) - 1, current + delta))
        line, start, end = rows[target]
        self.cursor = Position(line, min(end, start + visual_column))
        return rows[target]

    def paragraph(self, delta: int, selecting: bool = False) -> None:
        self._prepare_move(selecting)
        line = self.cursor.line
        if delta < 0:
            original = line
            while line > 0 and self.lines[line - 1].strip(): line -= 1
            if line == original and line > 0:
                line -= 1
                while line > 0 and not self.lines[line].strip(): line -= 1
                while line > 0 and self.lines[line - 1].strip(): line -= 1
        else:
            last = len(self.lines) - 1
            original = line
            while line < last and self.lines[line + 1].strip(): line += 1
            if line == original and line < last:
                line += 1
                while line < last and not self.lines[line].strip(): line += 1
                while line < last and self.lines[line + 1].strip(): line += 1
        self.cursor = Position(line, min(self.cursor.column, len(self.lines[line])))
        self._finish_horizontal_move()

    def _replace_selection(self, replacement: str) -> bool:
        bounds = self.selection_offsets()
        if bounds is None:
            return False
        start, finish = bounds
        combined = self.text[:start] + replacement + self.text[finish:]
        self.lines = combined.split("\n")
        self.cursor = self.position(start + len(replacement))
        self.anchor = None
        self.dirty = True
        return True

    def insert(self, value: str) -> None:
        if self._replace_selection(value): return
        off = self.offset()
        self.lines = (self.text[:off] + value + self.text[off:]).split("\n")
        self.cursor = self.position(off + len(value))
        self.dirty = True
        self._finish_horizontal_move()

    def backspace(self) -> None:
        if self._replace_selection(""): return
        off = self.offset()
        if off:
            self.lines = (self.text[: off - 1] + self.text[off:]).split("\n")
            self.cursor = self.position(off - 1)
            self.dirty = True
        self._finish_horizontal_move()

    def delete(self) -> None:
        if self._replace_selection(""): return
        off, text = self.offset(), self.text
        if off < len(text):
            self.lines = (text[:off] + text[off + 1 :]).split("\n")
            self.dirty = True

    def copy(self) -> str:
        selected = self.selected_text()
        if selected:
            self.clipboard = selected
        return selected

    def cut(self) -> str:
        selected = self.copy()
        if selected: self._replace_selection("")
        return selected

    def paste(self) -> None:
        if self.clipboard: self.insert(self.clipboard)

    def select_all(self) -> None:
        self.anchor = Position(0, 0)
        self.end(selecting=True, document=True)

    def character_description(self) -> str:
        line = self.lines[self.cursor.line]
        if self.cursor.column == len(line): return "end of line"
        return self.character_name(line[self.cursor.column])

    def word_description(self) -> str:
        """Describe the whitespace-delimited word at the current caret."""
        offset, text = self.offset(), self.text
        if offset >= len(text):
            return "end of file"
        if text[offset].isspace():
            return self.character_name(text[offset])
        end = offset
        while end < len(text) and not text[end].isspace():
            end += 1
        return self.spoken_text(text[offset:end])

    def paragraph_description(self) -> str:
        """Describe the complete blank-line-delimited block at the caret."""
        line = self.cursor.line
        if not self.lines[line].strip():
            return "blank"
        start = line
        while start > 0 and self.lines[start - 1].strip():
            start -= 1
        end = line + 1
        while end < len(self.lines) and self.lines[end].strip():
            end += 1
        # Sanitize each source line independently, then add safe structural
        # newlines for natural pauses between lines in the spoken paragraph.
        return "\n".join(self.spoken_text(value) for value in self.lines[start:end])

    @staticmethod
    def character_name(character: str) -> str:
        if character == " ": return "space"
        if character == "\t": return "tab"
        if character == "\n": return "new line"
        category = unicodedata.category(character)
        if category.startswith(("P", "S", "C")):
            return unicodedata.name(character, f"Unicode U+{ord(character):04X}").lower()
        return character

    @staticmethod
    def spoken_text(value: str) -> str:
        """Render controls safely and in words a screen reader can announce."""
        result: list[str] = []
        for character in value:
            if character == "\t":
                result.append(" tab ")
            elif unicodedata.category(character).startswith("C"):
                result.append(f" unicode {ord(character):04X} ")
            else:
                result.append(character)
        return "".join(result)

    def visual_row_description(self, row: tuple[int, int, int] | None = None) -> str:
        line_number, start, end = row or self.current_visual_row()
        value = self.lines[line_number][start:end]
        return self.spoken_text(value) if value.strip() else "blank"
