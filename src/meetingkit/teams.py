"""Read an optional Teams transcript and align it to the local audio clock."""
from __future__ import annotations

import re
import unicodedata
import zipfile
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from xml.etree import ElementTree

MAX_BYTES = 20 * 1024 * 1024
FILE = "teams_transcript.json"
_TIME = r"(?:\d{1,3}:)?\d{1,2}:\d{1,2}(?:[.,]\d{1,3})?"
_RANGE = re.compile(rf"^\[?({_TIME})\s*(?:--?>|→|–|-)\s*({_TIME})\]?\s*(.*)$")
_HEADER = re.compile(rf"^(.{{1,100}}?)\s+\[?({_TIME})\]?$")
_REVERSE = re.compile(rf"^\[?({_TIME})\]?\s+(.{{1,100}})$")


def _read(path):
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("请选择不超过 20 MB 的 Teams 会议脚本")
    if path.suffix.lower() == ".txt":
        data = path.read_bytes()
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        try:
            return data.decode("utf-8-sig")
        except UnicodeError:
            return data.decode("gb18030")
    if path.suffix.lower() != ".docx":
        raise ValueError("请选择 Teams 导出的 .docx 或 .txt 文件")
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > MAX_BYTES:
                raise ValueError("Word 文档正文过大，请改用 TXT")
            xml = z.read("word/document.xml")
        if b"<!DOCTYPE" in xml.upper():
            raise ValueError("不支持该 Word 文档格式")
        doc = ElementTree.fromstring(xml)
    except (KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise ValueError("无法读取 Word 文档，请从 Teams 重新导出") from exc
    lines = []
    for p in doc.iterfind(".//{*}p"):
        runs = []
        for node in p.iter():
            tag = node.tag.split("}")[-1]
            if tag == "t":
                runs.append(node.text or "")
            elif tag in ("br", "cr", "tab"):
                runs.append("\n")
        lines.append("".join(runs))
    return "\n".join(lines)


def _ms(value):
    fields = value.replace(",", ".").split(":")
    seconds = float(fields.pop())
    minutes = int(fields.pop())
    if seconds >= 60 or (fields and minutes >= 60):
        raise ValueError("Teams 脚本时间戳无效")
    return round(1000 * (3600 * int(fields[0] if fields else 0) + 60 * minutes + seconds))


def parse(path: Path) -> list[dict]:
    cues = []
    body = []
    start = end = None

    def flush():
        if start is None or not body:
            return
        name, _, inline = body[0].replace("：", ":", 1).partition(":")
        name = " ".join(name.split())
        text = " ".join([inline, *body[1:]]).strip()
        if name and text and len(name) <= 100:
            cues.append(dict(begin_ms=start, end_ms=end, name=name, text=text))

    lines = _read(path).splitlines()
    # Teams can print integer milliseconds without zero padding (.38 = 38ms).
    # Detect it by reversed intervals instead of reinterpreting decimal TXT times.
    unpadded = any(_ms(m[1]) > _ms(m[2]) and len(m[1].partition(".")[2]) in (1, 2)
                   for line in lines if (m := _RANGE.fullmatch(line.strip())))

    def stamp_ms(stamp):
        whole, dot, frac = stamp.partition(".")
        return _ms(whole) + int(frac) if dot and unpadded else _ms(stamp)

    for line in lines:
        line = line.strip()
        if not line:
            continue
        span = _RANGE.fullmatch(line)
        label = _HEADER.fullmatch(line)
        reverse = _REVERSE.fullmatch(line)
        if span:
            flush()
            start, end = map(stamp_ms, span.group(1, 2))
            if end <= start:
                raise ValueError("Teams 脚本的结束时间须晚于开始时间")
            body = [span[3]] if span[3] else []
        elif label or reverse:
            flush()
            name, stamp = label.groups() if label else reverse.group(2, 1)
            start, end, body = _ms(stamp), None, [name]
        elif start is not None:
            body.append(line)
    flush()
    if not cues:
        raise ValueError("未找到带时间戳、发言人和正文的发言，请选择 Teams 导出的会议脚本")
    cues.sort(key=lambda c: c["begin_ms"])
    for i, cue in enumerate(cues):
        if cue["end_ms"] is None:
            stop = cues[i + 1]["begin_ms"] if i + 1 < len(cues) else cue["begin_ms"] + 5000
            cue["end_ms"] = max(cue["begin_ms"] + 1, stop)
    return cues


def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFKC", s).casefold() if c.isalnum())


def attendees(cues):
    return list(dict.fromkeys(c["name"] for c in cues))


def align(sentences, cues, match, progress):
    """Find a clock offset from distinctive phrases, then vote by speaker.

    Text anchors survive different recording starts. For ambiguous phrases
    the timing only proposes candidates for semantic review.
    """
    def grams(text):
        return {text[i:i+2] for i in range(len(text)-1)}

    index = defaultdict(list)
    for i, cue in enumerate(cues):
        words = grams(_norm(cue["text"]))
        for word in words:
            index[word].append(i)
    anchors, offsets, similar = {}, [], {}
    for n, s in enumerate(sentences):
        words = grams(_norm(s["text"]))
        if not words:
            continue
        hits = Counter(i for word in words if len(index.get(word, ())) < 60 for i in index.get(word, ()))
        ranked = hits.most_common(2)
        if not ranked:
            continue
        similar[n] = [j for j, count in hits.most_common(3) if count >= 2]
        i, score = ranked[0]
        if score >= max(4, .72 * len(words)) and (len(ranked) == 1 or score > ranked[1][1] * 1.4):
            anchors[n] = i
            offsets.append(s["begin_ms"] - cues[i]["begin_ms"])
    offset = round(median(offsets)) if offsets else 0
    # Transcripts can start at very different times. Keep local timestamps
    # for playback and never ask the language model to invent a speaker.
    links = dict(anchors)
    starts = [c["begin_ms"] + offset for c in cues]
    keys = sorted(anchors)
    pending = [n for n in range(len(sentences)) if n not in anchors]
    for pos in range(0, len(pending), 45):
        batch = pending[pos:pos+45]
        if progress:
            progress("minutes", f"按语义匹配 Teams 发言 {pos//45+1}/{(len(pending)+44)//45}")
        candidates = set()
        for n in batch:
            # Local anchors also accommodate a pause partway through recording.
            k = bisect_left(keys, n)
            nearby = keys[max(0, k-2):k+2]
            drift = median([sentences[t]["begin_ms"] - starts[anchors[t]] for t in nearby]) if nearby else 0
            center = bisect_left(starts, sentences[n]["begin_ms"] - drift)
            candidates.update(range(max(0, center-6), min(len(cues), center+6)))
            candidates.update(similar.get(n, []))
            candidates.update(anchors[t] for t in nearby)
        if len(cues) <= 140:
            candidates = set(range(len(cues)))
        payload = {
            "asr": [[n, sentences[n]["begin_ms"], sentences[n]["text"]] for n in batch],
            "teams": [[i, starts[i], cues[i]["text"][:500]] for i in sorted(candidates)],
        }
        decisions = match(payload)
        if set(decisions) != set(batch):
            raise ValueError("Teams 语义匹配返回的段落不完整，请重试")
        for n, i in decisions.items():
            if n not in batch or (i is not None and (type(i) is not int or i not in candidates)):
                raise ValueError("Teams 发言匹配结果无效，请重试")
            if i is not None:
                links[n] = i

    votes = defaultdict(Counter)
    for n, i in links.items():
        s = sentences[n]
        votes[s["speaker_id"]][cues[i]["name"]] += max(1, s["end_ms"] - s["begin_ms"])
    if links:
        offset = round(median(sentences[n]["begin_ms"] - cues[i]["begin_ms"] for n, i in links.items()))
    result = {}
    for number, group in votes.items():
        if number >= 0 and group:
            name, score = group.most_common(1)[0]
            if score >= .85 * sum(group.values()) and score >= 4000:
                result[number] = name
    return offset, links, result


CALIBRATED = "calibrated.json"


def calibrate(sentences, cues, match, correct, progress=None):
    """Use Teams turns as the identity boundary. Only text is model-editable."""
    if not sentences:
        raise ValueError("缺少带时间的录音转写，无法对齐 Teams 脚本")
    names = attendees(cues)
    offset, links, inferred = align(sentences, cues, match, progress)
    groups = defaultdict(list)
    other = []
    for n, s in enumerate(sentences):
        if n in links:
            groups[links[n]].append(s)
        else:
            other.append(s)
    if not groups or (min(len(sentences), len(cues)) >= 20 and len(groups) < .05 * min(len(sentences), len(cues))):
        raise ValueError("未能对齐录音和 Teams 发言，请确认两份材料属于同一场会议")
    turns = []
    pairs = []
    for i, cue in enumerate(cues):
        local = groups[i]
        start = max(0, cue["begin_ms"] + offset)
        stop = start  # No matched recording for a Teams-only turn.
        if local:
            start = min(s["begin_ms"] for s in local)
            stop = max(s["end_ms"] for s in local)
        text = cue["text"]
        asr = " ".join(s["text"] for s in local)
        if asr and _norm(asr) != _norm(text):
            pairs.append({"id": i, "name": cue["name"], "teams": text, "asr": asr})
        turns.append(dict(begin_ms=start, end_ms=max(start, stop), text=text,
                          speaker_id=names.index(cue["name"]), teams_only=not local))
    # Bound each response; unchanged lines and single-source turns need no rewrite.
    batches = []
    size = 0
    for pair in pairs:
        length = len(pair["teams"]) + len(pair["asr"])
        if not batches or size + length > 5000 or len(batches[-1]) >= 45:
            batches.append([])
            size = 0
        batches[-1].append(pair)
        size += length
    for index, batch in enumerate(batches):
        if progress:
            progress("minutes", f"正在校准 Teams 与录音原文 {index + 1}/{len(batches)}")
        for key, text in correct(batch).items():
            if key not in {pair["id"] for pair in batch} or not isinstance(text, str) or not text.strip():
                raise ValueError("校准结果格式异常，请重试")
            turns[key]["text"] = text.strip()
    unknown = {}
    for s in other:
        speaker = s["speaker_id"]
        if speaker in inferred:
            number = names.index(inferred[speaker])
        else:
            number = unknown.setdefault(speaker, len(names) + len(unknown))
        turns.append({**s, "speaker_id": number})
    turns.sort(key=lambda s: s["begin_ms"])
    return turns
