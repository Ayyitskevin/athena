import json
import sys

for line in open(sys.argv[1]):
    try:
        d = json.loads(line)
    except json.JSONDecodeError:
        continue
    t = d.get("type")
    if t == "system" and d.get("subtype") == "hook_response":
        print(
            "HOOK", str(d.get("output") or d.get("stdout"))[:300].replace("\n", " | ")
        )
    elif t == "assistant":
        for c in d["message"]["content"]:
            if c["type"] == "tool_use":
                print("  >", c["name"], json.dumps(c["input"])[:220])
            elif c["type"] == "text" and c["text"].strip():
                print("TEXT", c["text"][:400].replace("\n", " "))
    elif t == "user":
        for c in (
            d["message"]["content"] if isinstance(d["message"]["content"], list) else []
        ):
            if isinstance(c, dict) and c.get("type") == "tool_result":
                txt = (
                    c["content"]
                    if isinstance(c["content"], str)
                    else json.dumps(c["content"])
                )
                print(
                    "  <",
                    "ERR" if c.get("is_error") else "ok",
                    txt[: int(sys.argv[2]) if len(sys.argv) > 2 else 200].replace(
                        "\n", " "
                    ),
                )
    elif t == "result":
        print(
            "RESULT",
            d.get("subtype"),
            "turns",
            d.get("num_turns"),
            "cost",
            d.get("total_cost_usd"),
            str(d.get("result"))[:600].replace("\n", " "),
        )
