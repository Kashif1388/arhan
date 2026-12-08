"""Every NotebookLM-style output is a prompt over the source context."""
import textwrap

from . import llm

BASE = ("You are a precise research assistant. Use ONLY the provided sources. "
        "If something is not in the sources, do not invent it.")


def _run(client, model, task, system, ctx, user, json_mode=False, temp=0.3):
    msgs = [
        {"role": "system", "content": f"[task:{task}] {BASE} {system}"},
        {"role": "user", "content": f"SOURCES:\n{ctx}\n\n{user}"},
    ]
    out = llm.complete(client, model, msgs, json_mode=json_mode, temperature=temp)
    return llm.parse_json(out) if json_mode else out


def chat_answer(client, model, history, question, passages):
    ctx = "\n\n".join(f"[{n}]\n{t}" for n, t in passages)
    msgs = [{"role": "system", "content":
             f"[task:chat] {BASE} Answer the question and cite source names in "
             f"[brackets]. If the answer is not in the sources, say so.\n\nSOURCES:\n{ctx}"}]
    msgs += history[-6:]
    msgs.append({"role": "user", "content": question})
    return llm.complete(client, model, msgs, temperature=0.2)


def study_guide(client, model, ctx):
    return _run(client, model, "study_guide",
        "Write a study guide in Markdown with sections: Overview, Key Concepts "
        "(bulleted), Glossary of Key Terms (term - definition), Important "
        "Details, 5 Short-Answer Practice Questions, and an Answer Key.",
        ctx, "Create the study guide.")


def briefing(client, model, ctx):
    return _run(client, model, "briefing",
        "Write a professional briefing document in Markdown with: Executive "
        "Summary, Key Findings, Supporting Details, Risks / Open Questions, "
        "and Recommended Next Steps.", ctx, "Create the briefing document.")


def faq(client, model, ctx, n=10):
    d = _run(client, model, "faq",
        'Return JSON: {"items":[{"q":"...","a":"..."}]}.', ctx,
        f"Write {n} frequently asked questions with clear answers.", json_mode=True)
    return d["items"]


def quiz(client, model, ctx, n=8):
    d = _run(client, model, "quiz",
        'Return JSON: {"items":[{"question":"...","options":["A","B","C","D"],'
        '"answer_index":0,"explanation":"..."}]}. Exactly 4 options each, '
        "one correct, plausible distractors.", ctx,
        f"Create a {n}-question multiple-choice quiz.", json_mode=True, temp=0.5)
    items = []
    for it in d["items"]:
        if len(it.get("options", [])) >= 2 and 0 <= int(it["answer_index"]) < len(it["options"]):
            it["answer_index"] = int(it["answer_index"])
            items.append(it)
    return items


def flashcards(client, model, ctx, n=12):
    d = _run(client, model, "flashcards",
        'Return JSON: {"items":[{"front":"...","back":"..."}]}.', ctx,
        f"Create {n} flashcards of key facts and terms.", json_mode=True)
    return d["items"]


def mindmap(client, model, ctx):
    return _run(client, model, "mindmap",
        'Return JSON tree: {"title":"...","children":[{"title":"...","children":[...]}]}. '
        "Max depth 3, 4-7 top-level branches, short labels (<=6 words).",
        ctx, "Create a mind map of the sources.", json_mode=True)


def podcast_script(client, model, ctx, minutes=4, style="Conversational deep-dive"):
    words = minutes * 150
    d = _run(client, model, "podcast",
        'Return JSON: {"turns":[{"speaker":"Host A","text":"..."},'
        '{"speaker":"Host B","text":"..."}]}. Two hosts, Host A (curious '
        "guide) and Host B (expert). Natural, engaging, with reactions and "
        "analogies, no stage directions, no markdown. Open with a hook and "
        f"end with a takeaway. Style: {style}.", ctx,
        f"Write a podcast script of about {words} words.", json_mode=True, temp=0.7)
    return [t for t in d["turns"] if t.get("text")]


def video_script(client, model, ctx, slides=6):
    d = _run(client, model, "video",
        'Return JSON: {"slides":[{"title":"...","bullets":["...","..."],'
        '"narration":"..."}]}. 3-4 short bullets (<=12 words) per slide; '
        "narration is 2-4 spoken sentences, no markdown.", ctx,
        f"Create a {slides}-slide explainer video: title slide first, "
        "summary slide last.", json_mode=True, temp=0.5)
    return d["slides"]


# ---------- formatting helpers ----------
def faq_markdown(items):
    return "\n\n".join(f"**Q{i}. {x['q']}**\n\n{x['a']}" for i, x in enumerate(items, 1))


def mindmap_to_dot(tree):
    lines = ["digraph G {", "rankdir=LR;", "bgcolor=transparent;",
             'node [shape=box, style="rounded,filled", fontname="Helvetica", '
             'fillcolor="#EEF2FF", color="#6366F1"];', 'edge [color="#9CA3AF"];']
    n = [0]

    def esc(s):
        return "\\n".join(textwrap.wrap(str(s), 28)).replace('"', "'")

    def walk(node, parent):
        nid = f"n{n[0]}"
        n[0] += 1
        lines.append(f'{nid} [label="{esc(node.get("title", ""))}"];')
        if parent:
            lines.append(f"{parent} -> {nid};")
        for c in node.get("children") or []:
            walk(c, nid)

    walk(tree, None)
    lines.append("}")
    return "\n".join(lines)
