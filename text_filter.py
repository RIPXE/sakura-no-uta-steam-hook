import json
import re
import sys
from collections import OrderedDict
from pathlib import Path


class ArtemisTextFilter:
    """Filter and deduplicate the tested Artemis thread for build 27669301.

    The game prints the localised ``system.indent`` sample ``「」（）『』`` every
    time a text layer is initialised.  Structurally observed in the 2027-01-01
    session:

    * 0 markers: ordinary cumulative dialogue/narration frame;
    * 1 marker: one freshly initialised message layer.  It carries either a
      normal dialogue/narration block (for example the first line after a
      choice) or the select window's option texts (unquoted, concatenated);
    * 2+ markers: backlog / save / load screens that re-render old history;
    * the backlog labels a chosen option with the standalone ``选择`` UI
      string, either alone (undecided choice) or in front of the chosen text.

    During normal advance the select window may append the two options to the
    currently displayed text page instead of producing a clean 1-marker frame.
    The fixed CN option sets from this build's scripts
    (``known_choices_cn.json``) are therefore matched directly; the 1-marker
    splitter remains as a fallback for unknown option sets.
    """

    GOOD_CONTEXT = "1401A5771"
    INDENT_SAMPLE = "「」（）『』"
    HISTORY_MARKER = INDENT_SAMPLE  # kept for callers that still use the old name
    # Backlog/history entries start with a ``YYYY/MM/DD HH:MM`` timestamp.
    # Anchor it to the start of the frame: a normal line that merely mentions a
    # date somewhere inside it must not be treated as history and dropped.
    HISTORY_DATE = re.compile(r"^\s*20\d{2}/\d{2}/\d{2}\s+\d{1,2}:\d{2}")
    CJK_OR_KANA = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
    QUOTED = re.compile(r"「[^」]*」")
    SPEAKER = re.compile(r"([\u4e00-\u9fffA-Za-z0-9_]{1,12})$")
    DIALOGUE_QUOTE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9_]{1,12}「")
    WHITESPACE = re.compile(r"\s+")
    SELECT_LABELS = ("选择", "選擇", "Select")
    OPTION_BREAK = re.compile(r"(?<=[。！？!?])(?=\S)")
    QUOTED_OPTION_BREAK = re.compile(r"(?<=[。！？!?…])「")
    CHOICE_PREFIX = "【选择】"
    KNOWN_CHOICES_FILE = "known_choices_cn.json"

    def __init__(self, known_choices_path=None):
        self.seen = OrderedDict()
        self.known_choices_path = (
            Path(known_choices_path)
            if known_choices_path is not None
            else Path(__file__).with_name(self.KNOWN_CHOICES_FILE)
        )
        self.warnings = []
        self.known_choices = self.load_known_choices()
        self.known_option_keys = {self.key(option) for group in self.known_choices for option in group}
        self.last_body = ""

    def warn(self, message):
        """Record and print a non-fatal configuration warning."""
        self.warnings.append(message)
        print(f"warning: {message}", file=sys.stderr)

    def load_known_choices(self):
        """Load the fixed CN option sets extracted from this build's scripts.

        This makes option detection independent of the frame shape: the select
        window sometimes prints both option texts appended to the currently
        displayed text page (0 markers), not only in a clean 1-marker frame.

        A missing, unreadable or malformed table still falls back to the
        generic splitter, but records a warning (and prints it) instead of
        degrading silently. The bridge copies these warnings into its log and
        ``/health`` response.
        """
        path = self.known_choices_path
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            self.warn(f"{path.name} not found; using the generic option splitter")
            return []
        except (OSError, UnicodeError) as exc:
            self.warn(
                f"could not read {path.name}: {exc}; using the generic option splitter"
            )
            return []
        try:
            data = json.loads(raw)
        except ValueError as exc:
            self.warn(
                f"invalid JSON in {path.name}: {exc}; using the generic option splitter"
            )
            return []
        if isinstance(data, dict):
            groups = data.get("choices")
            if groups is None:
                self.warn(
                    f"{path.name} has no 'choices' list; using the generic option splitter"
                )
                return []
        elif isinstance(data, list):
            groups = data
        else:
            self.warn(
                f"{path.name} must be a list or an object with 'choices'; using the generic option splitter"
            )
            return []
        if not isinstance(groups, list):
            self.warn(
                f"{path.name}: 'choices' is not a list; using the generic option splitter"
            )
            return []
        result = []
        skipped = 0
        for group in groups:
            if not isinstance(group, (list, tuple)):
                skipped += 1
                continue
            options = tuple(str(option).strip() for option in group if str(option).strip())
            if len(options) >= 2:
                result.append(options)
            else:
                skipped += 1
        if skipped:
            self.warn(
                f"{path.name}: ignored {skipped} malformed or too-short option group(s)"
            )
        if not result:
            self.warn(
                f"{path.name}: no usable option sets; using the generic option splitter"
            )
        return result

    def find_known_choice(self, body):
        """Find all options of a known choice printed contiguously in a frame."""
        best = None
        for options in self.known_choices:
            spans = []
            cursor = 0
            matched = True
            for option in options:
                index = body.find(option, cursor)
                if index < 0:
                    matched = False
                    break
                spans.append((index, index + len(option)))
                cursor = index + len(option)
            if not matched:
                continue
            if any(body[left[1] : right[0]].strip() for left, right in zip(spans, spans[1:])):
                continue
            start, end = spans[0][0], spans[-1][1]
            if best is None or start < best[0]:
                best = (start, end, options)
        return best

    def emit_known_choice(self, body, match):
        start, end, options = match
        parts = []
        prefix = body[:start]
        if prefix.strip():
            text = self.emit_new(prefix)
            if text:
                parts.append(text)
        choice = self.emit_choice(list(options))
        if choice:
            parts.append(choice)
        suffix = body[end:]
        if suffix.strip():
            text = self.emit_new(suffix)
            if text:
                parts.append(text)
        if not parts:
            return None
        return "\n".join(parts)

    def key(self, segment):
        return self.WHITESPACE.sub("", segment)

    def remember(self, segment):
        key = self.key(segment)
        if not key:
            return
        self.seen[key] = None
        self.seen.move_to_end(key)
        while len(self.seen) > 4096:
            self.seen.popitem(last=False)

    def remember_all(self, segments):
        for segment in segments:
            self.remember(segment)

    def segments(self, text):
        result = []
        cursor = 0
        for match in self.QUOTED.finditer(text):
            prefix = text[cursor : match.start()]
            speaker = self.SPEAKER.search(prefix)
            if speaker:
                narration = prefix[: speaker.start()].strip()
                if narration and self.CJK_OR_KANA.search(narration):
                    result.append(narration)
                segment = speaker.group(1) + match.group(0)
            else:
                segment = prefix + match.group(0)
            if segment.strip() and self.CJK_OR_KANA.search(segment):
                result.append(segment.strip())
            cursor = match.end()
        tail = text[cursor:].strip()
        if tail and self.CJK_OR_KANA.search(tail):
            result.append(tail)
        return result

    def split_indent(self, text):
        """Split the leading ``「」（）『』`` sample runs from a frame."""
        count = 0
        index = 0
        while text.startswith(self.INDENT_SAMPLE, index):
            count += 1
            index += len(self.INDENT_SAMPLE)
        return count, text[index:]

    def looks_like_dialogue(self, body):
        return bool(self.DIALOGUE_QUOTE.search(body))

    def is_select_artifact(self, segment):
        """Return True for backlog/save-screen ``选择`` label fragments."""
        value = segment.strip()
        if not value.startswith(self.SELECT_LABELS):
            return False
        while value.startswith(self.SELECT_LABELS):
            for label in self.SELECT_LABELS:
                if value.startswith(label):
                    value = value[len(label) :].lstrip()
                    break
        if not value:
            return True
        key = self.key(value)
        return key in self.seen or key in self.known_option_keys

    def split_options(self, body):
        """Split the select-window text buffer back into individual options.

        Options are printed back-to-back without a separator.  Strong sentence
        punctuation marks the boundary in every choice of this build observed
        so far; the quoted second option (``……「……」``) is handled by the
        second rule.  Mid-option ellipses are deliberately not used as a break
        because several options contain them (``她口中的里奈……竟然是冰川啊……``).
        """
        parts = [part.strip() for part in self.OPTION_BREAK.split(body) if part.strip()]
        if len(parts) == 1:
            match = self.QUOTED_OPTION_BREAK.search(body)
            if match and match.start() > 0:
                parts = [body[: match.start()].strip(), body[match.start() :].strip()]
        return parts

    def emit_choice(self, options):
        keys = [self.key(option) for option in options]
        if any(not key for key in keys):
            return None
        if all(key in self.seen for key in keys):
            # The same choice screen was re-shown (rollback / backlog jump).
            return None
        for option in options:
            self.remember(option)
        numbered = " ".join(f"{index}. {option}" for index, option in enumerate(options, 1))
        return f"{self.CHOICE_PREFIX}{numbered}"

    def emit_new(self, body):
        unseen = []
        for segment in self.segments(body):
            key = self.key(segment)
            if not key:
                continue
            if self.is_select_artifact(segment):
                self.remember(segment)
                continue
            if key not in self.seen:
                unseen.append(segment)
            self.remember(segment)
        if not unseen:
            return None
        return "\n".join(unseen)

    def clean(self, header, text):
        parts = header.split(":")
        if len(parts) < 7 or parts[5] != "Artemis" or parts[3].upper() != self.GOOD_CONTEXT:
            return None
        text = text.strip()
        if not text or len(text) > 12000:
            return None

        marker_count, body = self.split_indent(text)
        body = body.strip()
        previous_body = self.last_body
        self.last_body = body

        # The indent sample anywhere but as a leading run belongs to a
        # re-rendered history / save / backlog buffer; never emit it.
        if marker_count == 0 and self.INDENT_SAMPLE in body:
            return None

        # Dated log entries and frames that initialise several text layers are
        # history panels.  Only a leading ``YYYY/MM/DD HH:MM`` timestamp counts:
        # dialogue that mentions a date mid-sentence is normal text.  Drop
        # history without seeding ``seen``: after a rollback or backlog jump the
        # game replays the scene as plain frames, and that replay must be
        # allowed to reach the connected frontend again.
        if self.HISTORY_DATE.match(body) or marker_count >= 2:
            return None

        # A known option set printed contiguously is the most reliable choice
        # signal; the select window may append it to the current text page.
        known = self.find_known_choice(body)
        if known is not None:
            if previous_body.rstrip().endswith(known[2][0]):
                # Cumulative narration repeating the first option text (some
                # branches narrate the option again); not a new choice.
                remainder = body
                if remainder.startswith(known[2][0]):
                    remainder = remainder[len(known[2][0]) :]
                return self.emit_new(remainder)
            return self.emit_known_choice(body, known)

        if marker_count == 1:
            if not body:
                return None
            if self.is_select_artifact(body):
                return None
            if not self.looks_like_dialogue(body):
                options = self.split_options(body)
                if len(options) >= 2:
                    return self.emit_choice(options)
            # A newly initialised single message layer is new content (for
            # example the first line after a choice), not history.
            return self.emit_new(body)

        return self.emit_new(body)
