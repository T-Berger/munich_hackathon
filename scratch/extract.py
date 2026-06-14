import os

with open('main.py', 'r', encoding='utf-8') as f:
    content = f.read()

start_marker = 'return """<!DOCTYPE html>'
end_marker = '</html>"""'

start_idx = content.find(start_marker)
end_idx = content.find(end_marker, start_idx) + len(end_marker)

if start_idx == -1 or end_idx < len(end_marker):
    print("Could not find markers")
    exit(1)

html_content = content[start_idx + 10 : end_idx - 3]

os.makedirs('templates', exist_ok=True)
with open('templates/admin_dashboard.html', 'w', encoding='utf-8') as f:
    f.write(html_content)

new_content = content[:start_idx] + 'with open("templates/admin_dashboard.html", "r", encoding="utf-8") as f:\n        return f.read()\n' + content[end_idx:]

with open('main.py', 'w', encoding='utf-8') as f:
    f.write(new_content)
print("Extracted HTML successfully")
