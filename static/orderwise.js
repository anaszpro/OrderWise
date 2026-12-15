"use strict";

async function requestJSON(url, options, fallback = "The request failed. Try again.") {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error("Could not reach OrderWise. Check that the server is running and try again.", { cause: error });
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const validation = Array.isArray(detail) ? detail.map(issue => issue.msg).filter(Boolean).join(". ") : "";
    throw new Error(typeof detail === "string" ? detail : validation || fallback);
  }
  if (data === null) throw new Error("OrderWise returned an unreadable response. Try again.");
  return data;
}

function showStatus(element, message = "", state = "") {
  element.textContent = message;
  element.dataset.state = state;
}

function statusPill(label, tone) {
  const pill = document.createElement("span");
  pill.className = "status-pill";
  pill.dataset.tone = tone;
  pill.textContent = label;
  return pill;
}
