const form = document.getElementById("policy-form");
const summary = document.getElementById("summary");
const warningsList = document.getElementById("warnings");
const comparisonsList = document.getElementById("comparisons");
const notesList = document.getElementById("notes");
const indicators = document.getElementById("indicators");

function formatPercent(value) {
  return `${(value * 100).toFixed(2)}%`;
}

function renderSummary(summaryData) {
  const rows = Object.entries(summaryData)
    .map(([metric, stats]) => {
      return `
        <tr>
          <th>${metric.replace("_", " ")}</th>
          <td>${formatPercent(stats.mean)}</td>
          <td>${formatPercent(stats.p05)}</td>
          <td>${formatPercent(stats.p50)}</td>
          <td>${formatPercent(stats.p95)}</td>
        </tr>
      `;
    })
    .join("");

  summary.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Metric</th>
          <th>Mean</th>
          <th>P05</th>
          <th>P50</th>
          <th>P95</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

function renderList(container, items) {
  container.innerHTML = "";
  items.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item;
    container.appendChild(li);
  });
}

function renderIndicators(data) {
  const rows = Object.entries(data)
    .map(([name, series]) => {
      const preview = series.slice(0, 5).map((value) => value.toFixed(2)).join(", ");
      return `
        <tr>
          <th>${name.replace("_", " ")}</th>
          <td>${preview} ...</td>
        </tr>
      `;
    })
    .join("");

  indicators.innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Indicator</th>
          <th>Preview (first 5)</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  `;
}

async function runSimulation(payload) {
  const response = await fetch("/api/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error);
  }

  return data;
}

function renderError(message) {
  const paragraph = document.createElement("p");
  paragraph.className = "error";
  paragraph.textContent = message;
  summary.replaceChildren(paragraph);
  [warningsList, comparisonsList, notesList, indicators].forEach((container) => {
    container.replaceChildren();
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const formData = new FormData(form);
  const percentToFraction = (field) => parseFloat(formData.get(field)) / 100;
  const seed = formData.get("seed");
  const payload = {
    policy: {
      name: formData.get("name"),
      tax_change: percentToFraction("tax_change"),
      subsidy_change: percentToFraction("subsidy_change"),
      transfer_change: percentToFraction("transfer_change"),
      metadata: {
        country: formData.get("country"),
        regime: formData.get("regime"),
        year: formData.get("year"),
      },
    },
    simulations: Number(formData.get("simulations")),
    seed: seed === "" ? null : Number(seed),
    historical: [
      {
        name: "Sample episode (synthetic)",
        policy: {
          tax_change: -0.015,
          subsidy_change: 0.0,
          transfer_change: 0.001,
        },
        outcomes: { gdp_growth: 0.028, inflation: 0.045, poverty_rate: 0.14 },
        metadata: { country: "X", regime: "fixed-peg", year: "2012" },
      },
    ],
  };

  try {
    const data = await runSimulation(payload);
    renderSummary(data.summary);
    renderList(warningsList, data.warnings);
    renderList(comparisonsList, data.comparisons);
    renderList(notesList, data.notes);
    renderIndicators(data.indicators);
  } catch (error) {
    renderError(error.message);
  }
});

form.dispatchEvent(new Event("submit"));
