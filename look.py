"""The look of VierAugen: a printed form, stamps and pairs of eyes. Only HTML, no decisions."""
from html import escape

CSS = """<style>
[data-testid="stMainBlockContainer"]{padding-top:3.2rem;max-width:1160px}
.stApp{font-size:1.04rem}
[data-testid="stMain"] h1{letter-spacing:-.01em}
[data-testid="stSidebar"]{border-right:2px solid #141C17}
.st-key-page,.st-key-page>div,.st-key-page [role="radiogroup"]>div{width:100%!important}
.st-key-page [role="radiogroup"]{gap:0;counter-reset:n;border-top:1px solid #141C17;width:100%}
.st-key-page [role="radiogroup"] label{display:flex;flex-direction:row;align-items:baseline;width:100%;margin:0;padding:.42rem .5rem;border-bottom:1px solid #141C17;counter-increment:n}
.st-key-page [role="radiogroup"] label>div>div:first-child{display:none}
.st-key-page [role="radiogroup"] label::before{content:counter(n);font:500 .85rem "IBM Plex Mono",monospace;width:1.5rem}
.st-key-page [role="radiogroup"] label:has(input:checked){background:#141C17;color:#fff}
.st-key-page [role="radiogroup"] label:has(input:checked) p{color:#fff;font-weight:600}
.st-key-page [role="radiogroup"] label:has(input:focus-visible){outline:3px solid #1C6240;outline-offset:-3px}
[class*="st-key-card_"]{background:#FBFCF7;border:2px solid #141C17!important}
[data-testid="stCaptionContainer"]{color:#3D4B41}[data-testid="stCaptionContainer"] *{opacity:1}
.va-bars{border:2px solid #141C17;background:#FBFCF7;padding:.5rem 1rem .7rem}
.va-bars .r{display:grid;grid-template-columns:minmax(12rem,22rem) 1fr;gap:.2rem 1rem;align-items:center;padding:.3rem 0}
.va-bars .b{display:flex;align-items:center;gap:.5rem;font-family:"IBM Plex Mono",monospace}.va-bars .b i{height:22px;background:#A3B8A3}.va-bars .own i{background:#1C6240}
[data-testid="stMetric"]{border-left:3px solid #141C17;padding-left:.7rem}
[data-testid="stMetricValue"]{font-family:"IBM Plex Mono",monospace}

.va-pair{display:inline-flex;gap:7px;vertical-align:middle}
.va-eye{position:relative;width:48px;height:34px;border:3px solid #141C17;border-radius:50%;background:#fff;overflow:hidden}
.va-eye i{position:absolute;left:calc(50% - 8px);top:6px;width:16px;height:16px;border-radius:50%;background:#141C17;animation:va-look 7s infinite}
.va-eye u{position:absolute;inset:0 0 auto 0;height:0;background:#9DBB9C;border-bottom:3px solid #141C17;margin:-3px -3px 0;animation:va-blink 5s infinite}
.va-pair.tired u{height:62%;animation:va-droop 4.5s ease-in-out infinite}.va-pair.tired i{animation:none;top:12px}
.va-pair.unclear u{height:30%;animation:none}.va-pair.unclear i{animation:va-look 3.5s infinite}
.va-pair.small .va-eye{width:34px;height:24px;border-width:2px}.va-pair.small i{left:calc(50% - 6px);top:4px;width:12px;height:12px}.va-pair.small u{border-width:2px}
@keyframes va-look{0%,40%,100%{transform:none}48%,66%{transform:translateX(9px)}74%,92%{transform:translateX(-9px)}}
@keyframes va-blink{0%,92%,100%{height:0}96%{height:100%}}
@keyframes va-droop{0%,100%{height:50%}60%{height:88%}70%{height:88%}}
@keyframes va-press{0%{transform:rotate(-7deg) scale(1.7);opacity:0}100%{transform:rotate(-7deg) scale(1);opacity:1}}
@media (prefers-reduced-motion:reduce){.va-eye i,.va-eye u,.va-stamp{animation:none!important}}

.va-logo{display:flex;flex-direction:column;gap:.45rem}.va-logo b{font-size:1.9rem;line-height:1;font-weight:700}
.va-form{border:2px solid #141C17;background:#FBFCF7}
.va-two{display:grid;grid-template-columns:1fr 1fr}.va-two>div{padding:.7rem 1rem .9rem}.va-two>div+div{border-left:2px solid #141C17}
.va-form small{display:block;font-size:.86rem;color:#3D4B41}
.va-big{display:block;font-size:1.65rem;line-height:1.2;font-weight:700}
.va-row{display:flex;align-items:center;justify-content:space-between;gap:1rem;margin:.15rem 0 .4rem;flex-wrap:wrap}
.va-tab{width:100%;border-collapse:collapse;border:2px solid #141C17;background:#FBFCF7;color:#141C17}
.va-tab th{font-weight:600;text-align:left;font-size:.92rem;padding:.4rem .7rem;border-bottom:2px solid #141C17}
.va-tab td{border:0;border-bottom:1px solid #8FA592;border-left:1px solid #8FA592;padding:.42rem .7rem;overflow-wrap:anywhere;font-family:"IBM Plex Mono",monospace;font-size:.95rem}
.va-tab td:first-child{border-left:0;font-family:inherit;width:29%;padding-left:2.1rem;text-indent:-1.4rem}
.va-tab td:first-child span{display:inline-block;width:1.4rem;text-indent:0;font:500 .8rem "IBM Plex Mono",monospace;color:#3D4B41}
.va-tab tr.hit td{background:#FAD9D2;box-shadow:inset 0 -2px #B3261E}
.va-note{padding:.6rem .8rem;margin:0 0 .5rem;background:#FBFCF7;border:1px solid #8FA592;line-height:1.4}
.va-note b{margin-right:.35rem}.va-note.bad{border:2px solid #B3261E}.va-note.bad b{color:#A11F18}
.va-stamp{display:inline-block;transform:rotate(-7deg);border:4px double currentColor;padding:.25rem .9rem;font:700 1.7rem/1.15 "IBM Plex Sans Condensed",sans-serif;text-transform:uppercase;letter-spacing:.05em;animation:va-press .28s cubic-bezier(.2,.9,.3,1) both}
.va-stamp.ok{color:#1C6240}.va-stamp.no{color:#B3261E}.va-stamp.more{color:#24407A}
.va-done{display:flex;align-items:center;gap:1.8rem;padding:1rem 1.2rem;margin:.2rem 0 1rem;flex-wrap:wrap}.va-done p{margin:0;flex:1 1 16rem}
.va-grid{display:grid;grid-template-columns:7.5rem 1fr 1fr;border:2px solid #141C17;background:#FBFCF7}
.va-grid>div{padding:.8rem 1rem;border-left:1px solid #8FA592;border-top:1px solid #8FA592}.va-grid>.h{font-weight:600}
.va-grid>div:nth-child(-n+3){border-top:0}.va-grid>div:nth-child(3n+1){border-left:0}.va-grid p{margin:.45rem 0 0}
.va-grid .many{display:flex;flex-wrap:wrap;gap:.5rem 1rem}
@media(max-width:640px){.va-bars .r{grid-template-columns:1fr}.va-two{grid-template-columns:1fr}.va-two>div+div{border-left:0;border-top:2px solid #141C17}
 .va-grid{grid-template-columns:4rem 1fr 1fr}.va-grid>div{padding:.55rem .5rem}.va-tab{font-size:.9rem}.va-tab td,.va-tab th{padding:.4rem .45rem;font-size:.82rem}.va-tab td:first-child{padding-left:.45rem;text-indent:0}.va-tab td:first-child span{display:none}}
</style>"""


def eyes(state: str = "alert", small: bool = False) -> str:
    """One pair of eyes: alert, tired or unclear."""
    word = {"alert": "alert", "tired": "tired", "unclear": "not sure yet"}[state]
    return (f'<span class="va-pair {state}{" small" if small else ""}" role="img" aria-label="A pair of eyes: {word}">'
            + '<span class="va-eye"><i></i><u></u></span>' * 2 + "</span>")


def logo() -> str:
    return f'<div class="va-logo">{eyes(small=True)}<b>VierAugen</b><span>Four eyes for AI automations</span></div>'


def matrix() -> str:
    """How much checking is needed, drawn with pairs of eyes."""
    cell = lambda pairs, text: f'<div><div class="many">{pairs}</div><p>{text}</p></div>'  # noqa: E731
    return ('<div class="va-grid"><div></div><div class="h">Reviewer alert</div><div class="h">Reviewer tired or unclear</div>'
            '<div class="h">Low risk</div>' + cell(eyes(small=True), "One approval") + cell(eyes("tired", True), "One approval and a check question")
            + '<div class="h">High risk</div>' + cell(eyes(small=True), "One approval with evidence")
            + cell(eyes("tired", True) + eyes(small=True), "A second person must approve") + "</div>")


def status(risk: str, note: str, state: str, says: str, reasons: str, second: bool) -> str:
    """The head of the sheet: what the action is, and who is looking at it."""
    pairs = eyes(state) + (" " + eyes() if second else "")
    colour = "no" if risk == "high" else "ok"
    return (f'<div class="va-form va-two"><div><small>The action</small><div class="va-row"><span class="va-big">{"High" if risk == "high" else "Low"} risk</span>'
            f'<span class="va-stamp {colour}" style="font-size:1.05rem">{"Check closely" if risk == "high" else "Nothing found"}</span></div>{escape(note)}</div>'
            f'<div><small>The reviewer</small><div class="va-row"><span class="va-big">{escape(says)}</span><span class="va-row" style="margin:0">{pairs}</span></div>{escape(reasons)}</div></div>')


def table(head, rows) -> str:
    """rows: (marked, first cell, other cells ...), as plain text"""
    body = "".join(f'<tr{" class=hit" if hit else ""}><td><span>{n}</span>{escape(name)}</td>' + "".join(f"<td>{escape(c)}</td>" for c in cells) + "</tr>"
                   for n, (hit, name, *cells) in enumerate(rows, 1))
    return f'<table class="va-tab"><tr>{"".join(f"<th>{escape(h)}</th>" for h in head)}</tr>{body}</table>'


def bars(title: str, rows) -> str:
    """rows: (name, share, is it VierAugen)"""
    top = max(share for _, share, _ in rows)
    return (f'<div class="va-bars"><small>{escape(title)}</small>' + "".join(
        f'<div class="r{" own" if own else ""}"><span>{escape(name)}</span><span class="b"><i style="width:{share / top * 82:.1f}%"></i>{share:.1%}</span></div>'
        for name, share, own in rows) + "</div>")


def note(severity: str, message: str, from_model: bool = False) -> str:
    word = {"high": "Stop:", "medium": "Look:"}.get(severity, "Hint:")
    return (f'<div class="va-note{" bad" if severity == "high" else ""}"><b>{word}</b>{escape(message)}'
            + (" <i>(language model)</i>" if from_model else "") + "</div>")


def stamp(kind: str, word: str, text: str) -> str:
    return f'<div class="va-form va-done"><span class="va-stamp {kind}">{escape(word)}</span><p>{escape(text)}</p></div>'


def verdict(kind: str, word: str, text: str, label: str, amount: str, name: str) -> str:
    return (f'<div class="va-form va-two"><div><small>Result</small><div class="va-row" style="margin:.5rem 0 .8rem"><span class="va-stamp {kind}">{escape(word)}</span></div>{escape(text)}</div>'
            f'<div><small>{escape(label)}</small><span class="va-big" style="font-family:\'IBM Plex Mono\',monospace">{escape(amount)}</span>{escape(name)}</div></div>')
