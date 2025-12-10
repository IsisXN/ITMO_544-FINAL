cat > backend/resume_parser.py <<'PY'
from docx import Document
import PyPDF2
import re
import os

def _text_from_pdf(path):
    text_parts = []
    with open(path, 'rb') as f:
        reader = PyPDF2.PdfReader(f)
        for page in reader.pages:
            t = page.extract_text()
            if t:
                text_parts.append(t)
    return "\n".join(text_parts)

def _text_from_docx(path):
    doc = Document(path)
    return "\n".join(p.text for p in doc.paragraphs if p.text)

def parse_resume(file_path):
    data = {"personal": {}, "education": [], "experience": [], "skills": []}
    _, ext = os.path.splitext(file_path.lower())

    if ext == ".pdf":
        text = _text_from_pdf(file_path)
    elif ext in (".docx", ".doc"):
        text = _text_from_docx(file_path)
    else:
        raise ValueError("Unsupported file type")

    text = re.sub(r'\r\n?', '\n', text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    section = None
    for line in lines:
        l = line.lower()
        if re.search(r'\beducation\b', l):
            section = 'education'
            continue
        if re.search(r'\bwork experience\b|\bexperience\b', l):
            section = 'experience'
            continue
        if re.search(r'\bskills\b', l):
            section = 'skills'
            continue
        if re.search(r'\bpersonal\b|\bcontact\b|\bpersonal information\b', l):
            section = 'personal'
            continue

        if section == 'personal':
            if ':' in line:
                k, v = line.split(':', 1)
                data['personal'][k.strip()] = v.strip()
            else:
                if 'Email' not in data['personal']:
                    m = re.search(r'[\w\.-]+@[\w\.-]+', line)
                    if m:
                        data['personal']['Email'] = m.group(0)
                if 'Phone' not in data['personal']:
                    m = re.search(r'(\+?\d[\d\-\s]{6,}\d)', line)
                    if m:
                        data['personal']['Phone'] = m.group(0)
        elif section in ('education', 'experience'):
            data[section].append(line)
        elif section == 'skills':
            parts = re.split(r',|\u2022|-', line)
            for p in parts:
                s = p.strip()
                if s:
                    data['skills'].append(s)

    return data
PY
