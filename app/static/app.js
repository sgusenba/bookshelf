// Small progressive enhancements; every page also works without JavaScript.
(function () {
  // Genre tree filter (book form and genre admin page).
  document.addEventListener("input", function (event) {
    var input = event.target;
    if (!input.matches("[data-genre-filter]")) return;
    var scope = input.closest("fieldset, main") || document;
    var tree = scope.querySelector(".genre-tree");
    if (!tree) return;
    var q = input.value.trim().toLowerCase();
    var items = Array.prototype.slice.call(tree.querySelectorAll("li")).reverse();
    items.forEach(function (li) {
      var own = (li.dataset.name || "").indexOf(q) !== -1;
      var kids = li.querySelectorAll(":scope > details > ul > li, :scope > ul > li");
      var kidVisible = Array.prototype.some.call(kids, function (c) { return !c.hidden; });
      li.hidden = q !== "" && !(own || kidVisible);
      var details = li.querySelector(":scope > details");
      if (details && q !== "") details.open = kidVisible;
    });
  });

  // "+ Another author" button.
  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-add-author]");
    if (!button) return;
    var fieldset = button.closest("fieldset");
    var first = fieldset.querySelector("input[name=authors]");
    var clone = first.cloneNode();
    clone.value = "";
    fieldset.insertBefore(clone, fieldset.querySelector("datalist"));
    if (window.htmx) window.htmx.process(clone);
    clone.focus();
  });

  // Keyboard access for <label role=button> file pickers.
  document.addEventListener("keydown", function (event) {
    var label = event.target.closest("label.file-button");
    if (label && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      label.querySelector("input[type=file]").click();
    }
  });
})();
