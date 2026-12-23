// SPDX-License-Identifier: Apache-2.0
// Moving by dragging on the folder pages (specs/move-files): a file, the ticked files or a
// folder is dropped on another folder, in the tree, in the list, on a card or in the path at
// the top. A folder is known by its link. Without this script "Move to…" does the same.
(function () {
  "use strict";

  var FOLDERS = ".tree a, .folder-cards a, .lines a.line:not([data-view]), .page-way a";
  var OPEN_AFTER_MS = 700;
  var form = document.querySelector("form[data-move]");
  var status = document.querySelector("[data-moving]");
  if (!form || !status) {
    return;
  }
  var dragged = null;
  var over = null;
  var opening = 0;

  // The folder a link goes to, as "collection/path": "" for all folders, null for another link.
  function place(link) {
    var url = new URL(link.href);
    if (url.pathname !== "/browse" || url.searchParams.has("view")) {
      return null;
    }
    var collection = url.searchParams.get("collection") || "";
    var path = url.searchParams.get("path") || "";
    return path ? collection + "/" + path : collection;
  }

  function parent(folder) {
    return folder.indexOf("/") < 0 ? "" : folder.slice(0, folder.lastIndexOf("/"));
  }

  var here = place({ href: window.location.href }) || "";

  function box(link) {
    var row = link.closest("li, tr");
    return row ? row.querySelector('.pick input[type="checkbox"]') : null;
  }

  function what(link) {
    if (link.hasAttribute("data-view")) {
      var own = box(link);
      if (!own) {
        return null;
      }
      var boxes = own.checked
        ? Array.prototype.slice.call(document.querySelectorAll(".pick input:checked"))
        : [own];
      return {
        name: "file",
        values: boxes.map(function (one) {
          return one.value;
        }),
        text: boxes.length === 1 ? link.dataset.name : boxes.length + " files",
        from: here,
      };
    }
    var folder = link.matches(FOLDERS) && !link.closest(".page-way") ? place(link) : null;
    if (!folder) {
      return null;
    }
    return {
      name: "folder",
      values: [folder],
      text: folder.slice(folder.lastIndexOf("/") + 1),
      from: parent(folder),
    };
  }

  function takes(folder) {
    if (folder === null || !dragged || folder === dragged.from) {
      return false;
    }
    if (dragged.name === "file") {
      return folder !== "";
    }
    return (folder + "/").indexOf(dragged.values[0] + "/") !== 0;
  }

  function leave() {
    window.clearTimeout(opening);
    if (over) {
      over.classList.remove("drop-here");
    }
    over = null;
  }

  // A closed folder of the tree opens when the pointer rests on it.
  function openLater(link) {
    var branch = link.parentNode.querySelector(":scope > details:not([open])");
    if (branch) {
      opening = window.setTimeout(function () {
        branch.open = true;
      }, OPEN_AFTER_MS);
    }
  }

  function target(event) {
    var link = event.target.closest ? event.target.closest(FOLDERS) : null;
    return link && takes(place(link)) ? link : null;
  }

  document.addEventListener("dragstart", function (event) {
    var link = event.target.closest ? event.target.closest("a") : null;
    dragged = link ? what(link) : null;
    if (!dragged) {
      return;
    }
    var label = document.createElement("div");
    label.className = "drag-label";
    label.textContent = dragged.text;
    document.body.appendChild(label);
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", dragged.text);
    event.dataTransfer.setDragImage(label, -14, -6);
    window.setTimeout(function () {
      label.remove();
    }, 0);
  });

  document.addEventListener("dragover", function (event) {
    if (!dragged) {
      return;
    }
    var link = target(event);
    if (link !== over) {
      leave();
      over = link;
      if (link) {
        link.classList.add("drop-here");
        openLater(link);
      }
    }
    if (link) {
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
    }
  });

  document.addEventListener("drop", function (event) {
    var link = dragged ? target(event) : null;
    if (!link) {
      return;
    }
    event.preventDefault();
    var fields = dragged.values.map(function (value) {
      return [dragged.name, value];
    });
    fields.push(["to", place(link) || "/"]);
    fields.forEach(function (field) {
      var input = document.createElement("input");
      input.type = "hidden";
      input.name = field[0];
      input.value = field[1];
      input.dataset.dropped = "";
      form.appendChild(input);
    });
    status.textContent = "Moving " + dragged.text + "…";
    status.hidden = false;
    dragged = null;
    leave();
    form.submit();
  });

  document.addEventListener("dragend", function () {
    dragged = null;
    leave();
  });

  // The form of "New folder" is ready to type in when it opens, and Escape closes it.
  Array.prototype.forEach.call(document.querySelectorAll(".drop"), function (drop) {
    drop.addEventListener("toggle", function () {
      if (drop.open) {
        drop.querySelector('input[type="text"]').focus();
      }
    });
    drop.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && drop.open) {
        drop.open = false;
        drop.querySelector("summary").focus();
      }
    });
  });

  // The Back button can bring this page back as it was left.
  window.addEventListener("pageshow", function () {
    status.hidden = true;
    Array.prototype.forEach.call(form.querySelectorAll("[data-dropped]"), function (input) {
      input.remove();
    });
  });
})();
