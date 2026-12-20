/* Every item is present in the HTML. JavaScript adds filtering and shareable searches. */
(() => {
  const filters = document.getElementById("filters");
  if (!filters) return;

  const buttons = Array.from(filters.querySelectorAll("button[data-kind]"));
  const input = document.getElementById("keywords");
  const count = document.getElementById("count");
  const empty = document.getElementById("empty");
  const reset = document.getElementById("reset");
  const allButton = buttons.find(button => button.dataset.kind === "all");
  const normalise = text => text.normalize("NFKC").toLocaleLowerCase("ja").trim();
  const items = Array.from(document.querySelectorAll("#archive .item"), element => ({
    element,
    kind: element.dataset.kind,
    text: normalise(element.textContent + " " + element.dataset.terms)
  }));
  let selected = "all";

  function refresh() {
    const words = normalise(input.value).split(/[\s、,]+/u).filter(Boolean);
    let visible = 0;
    items.forEach(item => {
      const show = (selected === "all" || selected === item.kind) &&
        words.every(word => item.text.includes(word));
      item.element.hidden = !show;
      if (show) visible += 1;
    });
    buttons.forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.kind === selected));
    });
    count.textContent = visible === items.length ? "全" + items.length + "件" : visible + "件 / 全" + items.length + "件";
    empty.hidden = visible !== 0;
  }

  function restore() {
    const params = new URLSearchParams(location.search);
    const kind = params.get("type");
    selected = buttons.some(button => button.dataset.kind === kind) ? kind : "all";
    input.value = params.get("q") || "";
    refresh();
  }

  function update() {
    refresh();
    if (!["https:", "http:"].includes(location.protocol)) return;
    const url = new URL(location.href);
    if (selected === "all") url.searchParams.delete("type");
    else url.searchParams.set("type", selected);
    const query = input.value.trim();
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    history.replaceState(null, "", url);
  }

  buttons.forEach(button => button.addEventListener("click", () => {
    selected = button.dataset.kind;
    update();
  }));
  input.addEventListener("input", update);
  reset.addEventListener("click", () => {
    selected = "all";
    input.value = "";
    update();
    allButton.focus();
  });
  window.addEventListener("popstate", restore);
  restore();
  filters.hidden = false;
})();
