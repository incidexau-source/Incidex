// Incidex community reporting endpoint.
//
// Accepts JSON POSTs from v2/report.html, validates them, and creates a
// GitHub issue in incidexau-source/Incidex tagged 'community-report'. A
// human reviews the issue and (if accepted) runs scripts/add.py on the
// source URL to extract the incident into v2/data/incidents.csv.
//
// Required env: GITHUB_TOKEN
//   Fine-grained PAT, scope = this repo only, perms = Issues: write.
//   Set in Vercel: Project Settings -> Environment Variables.
//
// Spam defence: honeypot field. If filled, we return success without
// creating an issue (silent reject). More elaborate measures (Cloudflare
// Turnstile, rate limiting) can be layered on later.

const REPO = "incidexau-source/Incidex";
const LABELS = ["community-report"];
const MAX_LEN = {
  title: 200,
  description: 2000,
  location: 200,
  date_text: 50,
  email: 200,
  sources: 2000,
};

function clampString(value, max) {
  if (typeof value !== "string") return "";
  return value.trim().slice(0, max);
}

function looksLikeUrl(s) {
  return /^https?:\/\/[^\s]+/i.test(s);
}

function extractUrls(sources) {
  return sources
    .split(/[\s,;]+/)
    .map(s => s.trim())
    .filter(s => s && looksLikeUrl(s))
    .slice(0, 10);
}

function escapeMarkdown(s) {
  // Escape only characters that would damage layout — pipes, backticks.
  // Line breaks preserved. GitHub renders user content as markdown, so we
  // sandbox free-text within quote blocks or code spans where appropriate.
  return String(s || "").replace(/[`<>]/g, c => ({ "`": "\\`", "<": "&lt;", ">": "&gt;" })[c]);
}

function formatIssueBody(payload, urls, meta) {
  const descriptionBlock = payload.description
    ? payload.description.split(/\r?\n/).map(line => `> ${escapeMarkdown(line)}`).join("\n")
    : "> _(no description provided)_";

  return [
    "## Community-submitted incident report",
    "",
    "**Submitted via** incidex.org/v2/report",
    `**Received** ${meta.received_at}`,
    "",
    "### Sources",
    urls.length
      ? urls.map(u => `- ${u}`).join("\n")
      : "_(no sources provided)_",
    "",
    "### Reported date of incident",
    payload.date_text ? escapeMarkdown(payload.date_text) : "_(not provided)_",
    "",
    "### Reported location",
    payload.location ? escapeMarkdown(payload.location) : "_(not provided)_",
    "",
    "### Description (as entered by reporter)",
    descriptionBlock,
    "",
    "### Follow-up contact",
    payload.email
      ? `Reporter left email: \`${escapeMarkdown(payload.email)}\` (reporter consented to follow-up).`
      : "_(reporter did not leave contact details)_",
    "",
    "---",
    "",
    "### Reviewer checklist",
    "- [ ] At least one source is from a trustworthy outlet (mainstream media, court record, parliamentary report, verified community reporting outlet).",
    "- [ ] Incident passes the scope rule in `v2/SCHEMA.md` (criminal/physically threatening + anti-LGBTIQ hostility evidenced).",
    "- [ ] Not already documented in `v2/data/incidents.csv` (search by URL or location+date).",
    "- [ ] If accepted: run `python3 v2/scripts/add.py <source-url>` to extract into the dataset.",
    "- [ ] If rejected: comment with the reason before closing.",
  ].join("\n");
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    if (req.body && typeof req.body === "object") {
      resolve(req.body);
      return;
    }
    let data = "";
    req.on("data", chunk => { data += chunk; if (data.length > 1e6) reject(new Error("payload too large")); });
    req.on("end", () => {
      try { resolve(data ? JSON.parse(data) : {}); }
      catch (e) { reject(new Error("invalid JSON body")); }
    });
    req.on("error", reject);
  });
}

module.exports = async function handler(req, res) {
  res.setHeader("Content-Type", "application/json");

  if (req.method !== "POST") {
    res.statusCode = 405;
    return res.end(JSON.stringify({ error: "Method not allowed" }));
  }

  let body;
  try {
    body = await readJsonBody(req);
  } catch (e) {
    res.statusCode = 400;
    return res.end(JSON.stringify({ error: e.message }));
  }

  // Honeypot — if the hidden field was filled, silently accept but don't
  // forward. Bots see success; humans never fill it.
  if (body && typeof body.website === "string" && body.website.trim() !== "") {
    res.statusCode = 200;
    return res.end(JSON.stringify({ ok: true }));
  }

  const payload = {
    title:       clampString(body?.title, MAX_LEN.title),
    description: clampString(body?.description, MAX_LEN.description),
    sources:     clampString(body?.sources, MAX_LEN.sources),
    location:    clampString(body?.location, MAX_LEN.location),
    date_text:   clampString(body?.date_text, MAX_LEN.date_text),
    email:       clampString(body?.email, MAX_LEN.email),
  };

  const urls = extractUrls(payload.sources);

  if (urls.length === 0) {
    res.statusCode = 400;
    return res.end(JSON.stringify({
      error: "At least one trustworthy source URL (link to news reporting, court record or official statement) is required.",
    }));
  }

  if (!payload.description || payload.description.length < 20) {
    res.statusCode = 400;
    return res.end(JSON.stringify({
      error: "A description of at least 20 characters is required.",
    }));
  }

  const token = process.env.GITHUB_TOKEN;
  if (!token) {
    res.statusCode = 503;
    return res.end(JSON.stringify({
      error: "Reporting pipeline is not yet configured (GITHUB_TOKEN missing). Please email incidexau@gmail.com directly in the meantime.",
    }));
  }

  const issueTitle = payload.title
    ? `[Report] ${payload.title}`
    : `[Report] Community-submitted incident${payload.location ? ` — ${payload.location}` : ""}`;

  const issueBody = formatIssueBody(payload, urls, { received_at: new Date().toISOString() });

  try {
    const ghResponse = await fetch(`https://api.github.com/repos/${REPO}/issues`, {
      method: "POST",
      headers: {
        "Authorization": `Bearer ${token}`,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "incidex-report-endpoint",
      },
      body: JSON.stringify({
        title: issueTitle.slice(0, 250),
        body: issueBody,
        labels: LABELS,
      }),
    });

    if (!ghResponse.ok) {
      const text = await ghResponse.text();
      console.error("GitHub API error", ghResponse.status, text);
      res.statusCode = 502;
      return res.end(JSON.stringify({
        error: "Could not reach GitHub — please try again in a moment, or email incidexau@gmail.com.",
      }));
    }

    const issue = await ghResponse.json();
    res.statusCode = 200;
    return res.end(JSON.stringify({
      ok: true,
      issue_number: issue.number,
      issue_url: issue.html_url,
    }));
  } catch (err) {
    console.error("Unexpected error", err);
    res.statusCode = 500;
    return res.end(JSON.stringify({
      error: "Something went wrong submitting the report — please try again, or email incidexau@gmail.com.",
    }));
  }
};
