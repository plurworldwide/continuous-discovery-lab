// A deliberately simple starting point. Vibecode it from the discovery tree.
const STATUSES = ["Applied", "Interviewing", "Offer", "Rejected"];
const KEY = "job-tracker.applications";

function load() {
  try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
}
function save(apps) {
  try { localStorage.setItem(KEY, JSON.stringify(apps)); } catch { /* storage blocked: keep in memory */ }
}

let apps = load();

function render() {
  const board = document.getElementById("board");
  board.innerHTML = "";
  for (const status of STATUSES) {
    const col = document.createElement("section");
    col.className = "column";
    col.innerHTML = `<h2>${status}</h2>`;
    apps.filter(a => a.status === status).forEach(a => {
      const card = document.createElement("div");
      card.className = "card";
      card.innerHTML = `<b></b><span class="meta"></span><select></select>`;
      card.querySelector("b").textContent = a.company;
      card.querySelector(".meta").textContent = `${a.role} · applied ${a.applied}`;
      const sel = card.querySelector("select");
      STATUSES.forEach(s => sel.add(new Option(s, s, false, s === a.status)));
      sel.onchange = () => { a.status = sel.value; save(apps); render(); };
      col.appendChild(card);
    });
    board.appendChild(col);
  }
  document.getElementById("count").textContent = `${apps.length} applications`;
}

document.getElementById("add").onsubmit = e => {
  e.preventDefault();
  const f = new FormData(e.target);
  apps.push({ company: f.get("company"), role: f.get("role"), applied: f.get("applied"), status: "Applied" });
  save(apps);
  e.target.reset();
  render();
};

render();
