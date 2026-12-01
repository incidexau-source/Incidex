// Incidex community reporting endpoint.
//
// Accepts JSON POSTs from v2/report.html, validates them, and creates a
// GitHub issue in incidexau-source/Incidex.
//
// Two tracks:
//   - "documented" => requires source URL(s); label 'community-report'.
//                     Reviewer extracts into v2/data/incidents.csv.
//   - "anecdotal"  => witness/experiential account, URL optional;
//                     label 'anecdotal-report'. Does NOT go on the map.
//                     Feeds the "what the map doesn't show" counter.
//
// Required env: GITHUB_TOKEN (fine-grained PAT, Issues: write on this repo)
//
// Spam defence: honeypot. Honeypot-filled submissions return success
// silently without creating an issue.

const REPO = "incidexau-source/Incidex";
const LABEL_DOCUMENTED = "community-report";
const LABEL_ANECDOTAL  = "anecdotal-report";

const MAX_LEN = {
  title: 200,
  description: 2000,
  location: 200,
  date_text: 50,
  email: 200,
  sources: 2000,
};
const MIN_DESCRIPTION = { documented: 20, anecdotal: 40 };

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
  return String(s || "").replace(/[`<>]/g, c => ({ "`": "\\`", "<": "&lt;", ">": "&gt;" })[c]);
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

function formatDocumentedBody(payload, urls, meta) {
  const description = payload.description
    ? payload.description.split(/\r?\n/).map(line => `> ${escapeMarkdown(line)}`).join("\n")
    : "> _(no description provided)_";

  return [
    "## Documented incident — community submission",
    "",
    "**Submitted via** incidex.org/v2/report",
    `**Received** ${meta.received_at}`,
    "**Track:** `documented` — eligible for the map after review.",
    "",
    "### Sources",
    urls.map(u => `- ${u}`).join("\n"),
    "",
    "### Reported date of incident",
    payload.date_text ? escapeMarkdown(payload.date_text) : "_(not provided)_",
    "",
    "### Reported location",
    payload.location ? escapeMarkdown(payload.location) : "_(not provided)_",
    "",
    "### Description (as entered by reporter)",
    description,
    "",
    "### Follow-up contact",
    payload.email
      ? `Reporter left email: \`${escapeMarkdown(payload.email)}\` (consented to follow-up).`
      : "_(reporter did not leave contact details)_",
    "",
    "---",
    "",
    "### Reviewer checklist",
    "- [ ] At least one source is from a trustworthy outlet (mainstream media, court record, parliamentary report, verified community reporting outlet).",
    "- [ ] Incident passes the scope rule in `v2/SCHEMA.md`.",
    "- [ ] Not already in `v2/data/incidents.csv`.",
    "- [ ] If accepted: run `python3 v2/scripts/add.py <source-url>` and commit the new row. Close this issue.",
    "- [ ] If rejected: comment the reason, then close.",
  ].join("\n");
}

function formatAnecdotalBody(payload, urls, meta) {
  const description = payload.description
    ? payload.description.split(/\r?\n/).map(line => `> ${escapeMarkdown(line)}`).join("\n")
    : "> _(no description provided)_";

  return [
    "## Anecdotal / witness account — community submission",
    "",
    "**Submitted via** incidex.org/v2/report",
    `**Received** ${meta.received_at}`,
    "**Track:** `anecdotal` — does NOT go on the map. Counts toward the \"what the map doesn't show\" statistic.",
    "**Consent recorded:** reporter ticked the consent box confirming they understand how this will be handled and have not named an alleged perpetrator.",
    "",
    "### Related links (if any)",
    urls.length ? urls.map(u => `- ${u}`).join("\n") : "_(no links provided)_",
    "",
    "### Reported date of incident",
    payload.date_text ? escapeMarkdown(payload.date_text) : "_(not provided)_",
    "",
    "### Reported location",
    payload.location ? escapeMarkdown(payload.location) : "_(not provided)_",
    "",
    "### Account (as entered by reporter)",
    description,
    "",
    "### Follow-up contact",
    payload.email
      ? `Reporter left email: \`${escapeMarkdown(payload.email)}\` (consented to follow-up).`
      : "_(anonymous submission; no contact details)_",
    "",
    "---",
    "",
    "### Reviewer checklist",
    "- [ ] Account does not name an alleged perpetrator (redact if needed before accepting).",
    "- [ ] Not a duplicate of an existing anecdotal report.",
    "- [ ] Appears to be a genuine report (not spam / abuse / test).",
    "- [ ] If accepted: close this issue (counter picks up all `anecdotal-report` issues).",
    "- [ ] If rejected: remove the `anecdotal-report` label (so it isn't counted), comment the reason, and close.",
  ].join("\n");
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

  // Honeypot
  if (body && typeof body.website === "string" && body.website.trim() !== "") {
    res.statusCode = 200;
    return res.end(JSON.stringify({ ok: true }));
  }

  const reportType = (body?.report_type === "anecdotal") ? "anecdotal" : "documented";

  const payload = {
    title:       clampString(body?.title, MAX_LEN.title),
    description: clampString(body?.description, MAX_LEN.description),
    sources:     clampString(body?.sources, MAX_LEN.sources),
    location:    clampString(body?.location, MAX_LEN.location),
    date_text:   clampString(body?.date_text, MAX_LEN.date_text),
    email:       clampString(body?.email, MAX_LEN.email),
    consent:     body?.consent === true,
  };

  const urls = extractUrls(payload.sources);

  // Validation
  if (reportType === "documented" && urls.length === 0) {
    res.statusCode = 400;
    return res.end(JSON.stringify({
      error: "Documented reports require at least one trustworthy source URL (link to news reporting, court record or official statement).",
    }));
  }

  const minDesc = MIN_DESCRIPTION[reportType];
  if (!payload.description || payload.description.length < minDesc) {
    res.statusCode = 400;
    return res.end(JSON.stringify({
      error: `A description of at least ${minDesc} characters is required.`,
    }));
  }

  if (reportType === "anecdotal" && !payload.consent) {
    res.statusCode = 400;
    return res.end(JSON.stringify({
      error: "Anecdotal reports require you to tick the consent box confirming how the report will be handled.",
    }));
  }

  const token = process.env.GITHUB_TOKEN;
  if (!token) {
    res.statusCode = 503;
    return res.end(JSON.stringify({
      error: "Reporting pipeline is not yet configured (GITHUB_TOKEN missing). Please email incidexau@gmail.com directly in the meantime.",
    }));
  }

  const meta = { received_at: new Date().toISOString() };
  let label, issueTitle, issueBody;

  if (reportType === "anecdotal") {
    label = LABEL_ANECDOTAL;
    issueTitle = payload.title
      ? `[Anecdotal] ${payload.title}`
      : `[Anecdotal] Witness account${payload.location ? ` — ${payload.location}` : ""}`;
    issueBody = formatAnecdotalBody(payload, urls, meta);
  } else {
    label = LABEL_DOCUMENTED;
    issueTitle = payload.title
      ? `[Report] ${payload.title}`
      : `[Report] Community-submitted incident${payload.location ? ` — ${payload.location}` : ""}`;
    issueBody = formatDocumentedBody(payload, urls, meta);
  }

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
        labels: [label],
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
      track: reportType,
    }));
  } catch (err) {
    console.error("Unexpected error", err);
    res.statusCode = 500;
    return res.end(JSON.stringify({
      error: "Something went wrong submitting the report — please try again, or email incidexau@gmail.com.",
    }));
  }
};
