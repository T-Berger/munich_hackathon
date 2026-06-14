import os
import json
import re

with open('agents/curator_agent.py', 'r', encoding='utf-8') as f:
    content = f.read()

def extract_and_replace(content, var_name, start_token, end_token, new_var_ref):
    start_idx = content.find(start_token)
    if start_idx == -1: return content, None
    end_idx = content.find(end_token, start_idx + len(start_token)) + len(end_token)
    
    # Extract the actual value inside the quotes
    val_start = content.find('\"\"\"', start_idx) + 3
    if content[val_start] == '\\':
        val_start += 2 # skip \ and newline
    val_end = content.rfind('\"\"\"', start_idx, end_idx)
    extracted_val = content[val_start:val_end].strip()

    # Replace with the new code
    new_content = content[:start_idx] + new_var_ref + content[end_idx:]
    return new_content, extracted_val

# We will load them in curator_agent.py dynamically, or just load them once globally.
import_json_code = """import json
import os

with open(os.path.join("prompts", "curator_prompts.json"), "r", encoding="utf-8") as _f:
    _PROMPTS = json.load(_f)

"""

# For SYSTEM_INSTRUCTION
content, sys_inst = extract_and_replace(
    content, 
    "SYSTEM_INSTRUCTION", 
    "SYSTEM_INSTRUCTION = \"\"\"\\", 
    "\"\"\"\n", 
    "SYSTEM_INSTRUCTION = _PROMPTS[\"SYSTEM_INSTRUCTION\"]\n"
)

# For prompt in evaluate_draft
# prompt = f"""..."""
# Wait, this one uses f-strings! f"""..."""
# We can't just put f-strings in JSON. We'd have to use .format()
content, eval_prompt = extract_and_replace(
    content,
    "prompt",
    "prompt = f\"\"\"",
    "\"\"\"\n",
    "prompt = _PROMPTS[\"EVALUATE_DRAFT\"].format(\n        discord_copy=draft.discord_copy,\n        linkedin_copy=draft.linkedin_copy,\n        blog_copy=draft.blog_copy\n    )\n"
)

# For cluster_instruction
content, cluster_inst = extract_and_replace(
    content,
    "cluster_instruction",
    "cluster_instruction = \"\"\"\\",
    "\"\"\"\n",
    "cluster_instruction = _PROMPTS[\"CLUSTER_INSTRUCTION\"]\n"
)

# For refine_instruction
# refine_instruction = f"""...""" uses {instruction}, {draft.discord_copy}, {draft.linkedin_copy}, {draft.blog_copy}
content, refine_inst = extract_and_replace(
    content,
    "refine_instruction",
    "refine_instruction = f\"\"\"\\",
    "\"\"\"\n",
    "refine_instruction = _PROMPTS[\"REFINE_INSTRUCTION\"].format(\n        instruction=instruction,\n        discord_copy=draft.discord_copy,\n        linkedin_copy=draft.linkedin_copy,\n        blog_copy=draft.blog_copy\n    )\n"
)

# Prepend the import code right after "import logging"
idx = content.find("import logging")
if idx != -1:
    idx += len("import logging\n")
    content = content[:idx] + "\n" + import_json_code + content[idx:]

os.makedirs("prompts", exist_ok=True)
with open("prompts/curator_prompts.json", "w", encoding="utf-8") as f:
    json.dump({
        "SYSTEM_INSTRUCTION": sys_inst,
        "EVALUATE_DRAFT": eval_prompt.replace("{draft.", "{"), # Strip out the draft. part since we pass the properties directly
        "CLUSTER_INSTRUCTION": cluster_inst,
        "REFINE_INSTRUCTION": refine_inst.replace("{draft.", "{")
    }, f, indent=2, ensure_ascii=False)

with open("agents/curator_agent.py", "w", encoding="utf-8") as f:
    f.write(content)

print("Prompts extracted successfully")
