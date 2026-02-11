// frontend/static/chat.js

document.addEventListener("DOMContentLoaded", () => {
  const moodEl = document.getElementById("mood");
  const panel = document.getElementById("researchPanel");
  const bibBlock = document.getElementById("bibBlock");
  const papersBlock = document.getElementById("papersBlock");

  const btnGenerate = document.getElementById("btnGeneratePaper");
  const out = document.getElementById("researchOutput");

  const btnTex = document.getElementById("btnDownloadTex");
  const btnBib = document.getElementById("btnDownloadBib");
  const btnZip = document.getElementById("btnDownloadZip");

  // ✅ Feature-6 UI elements (must exist in chat.html)
  const btnApprove = document.getElementById("btnApprovePaper");
  const reviewerBox = document.getElementById("reviewerNotesBox");

  function hideDownloadButtons() {
    if (btnTex) btnTex.style.display = "none";
    if (btnBib) btnBib.style.display = "none";
    if (btnZip) btnZip.style.display = "none";
    if (btnApprove) btnApprove.style.display = "none";
    if (reviewerBox) reviewerBox.style.display = "none";
  }

  function extractSessionIdFromPath(p) {
    // Example:
    // backend/storage/research_sessions/s_xxx/outputs/analysis.json
    if (!p || typeof p !== "string") return null;
    const marker = "/research_sessions/";
    if (!p.includes(marker)) return null;
    try {
      return p.split(marker)[1].split("/")[0] || null;
    } catch {
      return null;
    }
  }

  function updateResearchUI() {
    const mood = moodEl?.value || "";
    const isResearch = mood.startsWith("research");

    if (panel) panel.style.display = isResearch ? "block" : "none";
    if (bibBlock) bibBlock.style.display = (mood === "research_std" || mood === "research_pro") ? "block" : "none";
    if (papersBlock) papersBlock.style.display = (mood === "research_pro") ? "block" : "none";

    // Mood change হলে পুরোনো downloads/approval UI hide
    hideDownloadButtons();
  }

  if (moodEl) {
    moodEl.addEventListener("change", updateResearchUI);
    updateResearchUI();
  } else {
    hideDownloadButtons();
  }

  if (btnGenerate) {
    btnGenerate.addEventListener("click", async () => {
      // Each run start: hide old buttons + approval UI
      hideDownloadButtons();

      const mood = moodEl?.value || "default";
      const topic = (document.getElementById("researchTopic")?.value || "").trim();
      const dataset = document.getElementById("datasetFile")?.files?.[0];
      const bib = document.getElementById("bibFile")?.files?.[0];
      const papersZip = document.getElementById("papersZip")?.files?.[0];
      const template = document.getElementById("latexTemplate")?.value || "ieee";

      if (!topic) return alert("Topic is required");
      if (!dataset) return alert("Dataset file is required");

      // Mode validation
      if ((mood === "research_std" || mood === "research_pro") && !bib) {
        return alert("This mode requires a .bib file");
      }

      const fd = new FormData();
      fd.append("mood", mood);
      fd.append("topic", topic);
      fd.append("template", template);
      fd.append("dataset", dataset);
      if (bib) fd.append("bib", bib);
      if (papersZip) fd.append("papers_zip", papersZip);

      if (out) out.textContent = "Generating... (offline)";

      try {
        const res = await fetch("/research/generate", { method: "POST", body: fd });

        if (!res.ok) {
          const errText = await res.text();
          if (out) out.textContent = `Server Error (${res.status}):\n${errText}`;
          return;
        }

        const data = await res.json();
        if (out) out.textContent = JSON.stringify(data, null, 2);

        // Prefer backend session_id (new), fallback to parsing analysis_json (old)
        const sessionId = data?.session_id || extractSessionIdFromPath(data?.outputs?.analysis_json);

        // Download TEX
        if (btnTex && sessionId && data?.outputs?.draft_tex) {
          btnTex.style.display = "inline-block";
          btnTex.onclick = () => {
            window.location.href = `/research/download/tex?session_id=${sessionId}`;
          };
        }

        // Download BIB (if exists)
        if (btnBib && sessionId && data?.outputs?.references_bib) {
          btnBib.style.display = "inline-block";
          btnBib.onclick = () => {
            window.location.href = `/research/download/bib?session_id=${sessionId}`;
          };
        }

        // ✅ Feature-6 approval logic
        const requiresApproval = !!data?.requires_approval; // research_pro -> true
        const approved = !!data?.approved;                  // approved.json exists?

        // If pro mode: show reviewer box + approve button, and hide ZIP until approved
        if (requiresApproval) {
          if (reviewerBox) {
            reviewerBox.style.display = "block";
            const notesPath = data?.outputs?.reviewer_notes || "(reviewer_notes.md not found)";
            reviewerBox.textContent =
              "Peer Reviewer Notes generated.\n" +
              "Human-in-the-loop: Please review the notes before final export.\n\n" +
              "Reviewer notes path:\n" + notesPath + "\n\n" +
              "Status: " + (approved ? "APPROVED ✅" : "NOT APPROVED ❌") + "\n";
          }

          if (btnApprove && sessionId && !approved) {
            btnApprove.style.display = "inline-block";
            btnApprove.onclick = async () => {
              try {
                const fd2 = new FormData();
                fd2.append("session_id", sessionId);

                const r2 = await fetch("/research/approve", { method: "POST", body: fd2 });
                if (!r2.ok) {
                  const t = await r2.text();
                  alert("Approval failed: " + t);
                  return;
                }

                const j2 = await r2.json();
                if (j2?.ok) {
                  alert("Approved! Now you can download ZIP.");
                  if (btnApprove) btnApprove.style.display = "none";

                  // Now show ZIP
                  if (btnZip) {
                    btnZip.style.display = "inline-block";
                    btnZip.onclick = () => {
                      window.location.href = `/research/download/zip?session_id=${sessionId}`;
                    };
                  }

                  // Update reviewer box text
                  if (reviewerBox) {
                    reviewerBox.textContent =
                      (reviewerBox.textContent || "") + "\nApproved ✅ You may download ZIP now.\n";
                  }
                } else {
                  alert("Approval failed (unknown).");
                }
              } catch (e) {
                alert("Approval error: " + e);
              }
            };
          }

          // ZIP only if already approved
          if (btnZip && sessionId && approved) {
            btnZip.style.display = "inline-block";
            btnZip.onclick = () => {
              window.location.href = `/research/download/zip?session_id=${sessionId}`;
            };
          } else {
            if (btnZip) btnZip.style.display = "none";
          }

        } else {
          // Non-pro modes: ZIP always available if sessionId exists
          if (reviewerBox) reviewerBox.style.display = "none";
          if (btnApprove) btnApprove.style.display = "none";

          if (btnZip && sessionId) {
            btnZip.style.display = "inline-block";
            btnZip.onclick = () => {
              window.location.href = `/research/download/zip?session_id=${sessionId}`;
            };
          }
        }

      } catch (e) {
        if (out) out.textContent = "Client Error: " + e;
      }
    });
  }
});
