const examples = [
  "How far did I run last week?",
  "How was my sleep last week compared with usual?",
  "What HRV do you expect for the next night?",
  "Qual è stata la notte con il recupero più basso a dicembre?",
  "How many calories did I burn last week?",
];
const badges = {
  answered: "Answered from records", no_data: "Nothing recorded", unsupported: "Outside its scope",
  unverified: "Blocked by the check", failed: "Not sent",
};
const problems = {
  model_unavailable: "The model service did not respond. If the page has been open for about an hour, the access token may have expired: restart the program.",
  number_not_in_results: "The model wrote a number that is not in the function results, so its answer was discarded.",
  median_called_average: "The model called a median an average twice, so its answer was discarded.",
};
const find = (id) => document.getElementById(id);
const form = find("ask"), input = find("question"), answers = find("answers");
let status = null, busy = false;

/** Create an element. Text is never read as HTML. */
function make(tag, className, ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  element.append(...children);
  return element;
}

const label = (key) => key.replaceAll("_", " ");
function readable(value) {
  if (value === null) return "—";
  if (Array.isArray(value)) return value.map(readable).join("; ");
  if (typeof value === "object") return Object.entries(value).map(([key, item]) => `${label(key)} ${readable(item)}`).join(", ");
  return String(value);
}

function step({ function: name, arguments: given, result }) {
  const text = given && typeof given === "object" ? Object.entries(given).map(([key, value]) => `${key}: ${readable(value)}`).join(", ") : "";
  const values = make("dl");
  for (const [key, value] of Object.entries(result)) values.append(make("dt", "", label(key)), make("dd", "", readable(value)));
  return make("details", "", make("summary", "", make("code", "", `${name}(${text})`)), values);
}

function show(box, reply) {
  box.replaceChildren(make("span", `badge ${reply.status}`, badges[reply.status] ?? reply.status), make("p", "", reply.text));
  if (reply.status === "failed") return;
  if (problems[reply.problem]) box.append(make("p", "check", problems[reply.problem]));
  const steps = make("div", "steps");
  if (reply.steps.length) {
    steps.append(make("h2", "", "Functions called and data used"), ...reply.steps.map(step));
  } else steps.append("No function was called and no record was read.");
  box.append(steps);
  if (reply.status === "answered") {
    box.append(make("p", "check", "Checked: every number above comes from these results. The check cannot tell whether it is the right number for your question."));
  }
  box.append(make("p", "check", `${reply.seconds} s${status.paid ? ` · about $${reply.cost_usd.toFixed(4)}` : ""}`));
}

function refresh() {
  find("status").textContent = status ? `${status.model} · ${status.left} of ${status.limit} questions left` : "Not connected";
  const blocked = busy || !status || status.left <= 0;
  for (const control of document.querySelectorAll("button, input")) control.disabled = blocked;
}

async function send(question) {
  if (busy) return;
  busy = true;
  refresh();
  const box = make("div", "answer", make("p", "", "Reading the records…"));
  const item = make("li", "", make("p", "question", question), box);
  answers.append(item);
  item.scrollIntoView({ block: "nearest" });
  try {
    const response = await fetch("api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }),
    });
    const reply = await response.json();
    if (!response.ok) throw new Error(typeof reply.detail === "string" ? reply.detail : "The question was not accepted.");
    status.left = reply.left;
    show(box, reply);
  } catch (error) {
    show(box, { status: "failed", text: error instanceof TypeError ? "The program is not running on this computer." : error.message });
  }
  busy = false;
  refresh();
  item.scrollIntoView({ block: "nearest" });
  input.focus({ preventScroll: true });
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || busy) return;
  input.value = "";
  send(question);
});
for (const question of examples) {
  const button = make("button", "", question);
  button.type = "button";
  button.addEventListener("click", () => send(question));
  find("examples").append(button);
}
refresh();
fetch("api/status").then((response) => response.json()).then((result) => {
  status = result;
  input.maxLength = status.max_length;
  const day = new Date(`${status.today}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  find("today").textContent = `For the assistant, today is ${day}.`;
  if (status.paid) find("paid").textContent = "Questions go to Google Gemini, so do not write personal data.";
  refresh();
}).catch(refresh);
