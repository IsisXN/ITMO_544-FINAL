cat > frontend/script.js <<'JS'
const form = document.getElementById("uploadForm");
const responseBox = document.getElementById("response");
const fileInput = document.getElementById("resumeFile");

let API_BASE = ""; // will try to load /backend.txt if present

async function loadBackendUrl() {
  try {
    const r = await fetch('/backend.txt', {cache: "no-store"});
    if (r.ok) {
      const ip = (await r.text()).trim();
      if (ip) {
        API_BASE = ip.startsWith('http') ? ip : `http://${ip}`;
      }
    }
  } catch (e) {
    // ignore and use same-origin
  }
}
loadBackendUrl();

function validateFile(file) {
  const allowed = ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'];
  const maxBytes = 2 * 1024 * 1024; // 2MB
  if (!allowed.includes(file.type) && !file.name.toLowerCase().endsWith('.docx') && !file.name.toLowerCase().endsWith('.pdf')) {
    throw new Error('Unsupported file type. Allowed: PDF, DOCX.');
  }
  if (file.size > maxBytes) {
    throw new Error('File too large. Max 2 MB.');
  }
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  responseBox.textContent = "";

  const file = fileInput.files[0];
  if (!file) {
    responseBox.textContent = "No file chosen";
    return;
  }

  try {
    validateFile(file);
  } catch (err) {
    responseBox.textContent = "Validation error: " + err.message;
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  responseBox.textContent = "Uploading...";

  const url = (API_BASE || "") + "/upload";
  try {
    const res = await fetch(url, { method: "POST", body: formData });
    if (!res.ok) {
      let text;
      try { text = await res.json(); } catch { text = await res.text(); }
      throw new Error("Server error: " + res.status + " - " + JSON.stringify(text));
    }
    const data = await res.json();
    responseBox.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    responseBox.textContent = "Error: " + err.message;
  }
});
JS
