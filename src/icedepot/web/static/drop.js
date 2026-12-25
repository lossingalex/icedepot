// SPDX-License-Identifier: Apache-2.0
// Dropping a folder or files on the archive page (specs/archive-page). A browser gives a page the
// names of what was dropped, not where it is: the names, and the size and time of a dropped file, are
// sent to IceDepot, which finds the real folder. No file is read or sent. Without this script the buttons and the path field do the same.
(function () {
  "use strict";

  var MOST_NAMES = 2000;
  var KEPT = ["into", "keep_name", "previews", "preview_size", "clips", "clip_length"];
  var form = document.querySelector("form[data-drop]");
  var over = document.querySelector("[data-drop-over]");
  if (!form || !over || !window.DataTransferItem || !DataTransferItem.prototype.webkitGetAsEntry) {
    return;
  }
  var inside = 0;
  var sending = false;

  function hasFiles(event) {
    var types = event.dataTransfer ? event.dataTransfer.types : [];
    return Array.prototype.indexOf.call(types, "Files") >= 0;
  }

  function show(on) {
    if (!on) {
      inside = 0;
    }
    over.hidden = !on;
  }

  // The names in a folder. A browser gives them in parts, until an empty one.
  function namesIn(folder) {
    return new Promise(function (resolve, reject) {
      var reader = folder.createReader();
      var names = [];
      (function next() {
        reader.readEntries(function (part) {
          part.forEach(function (entry) {
            names.push(entry.name);
          });
          if (part.length && names.length < MOST_NAMES) {
            next();
          } else {
            resolve(names.slice(0, MOST_NAMES));
          }
        }, reject);
      })();
    });
  }

  function describe(entry) {
    if (!entry.isDirectory) {
      return new Promise(function (resolve, reject) {
        entry.file(function (file) {
          resolve({ name: entry.name, size: file.size, modified: Math.round(file.lastModified) });
        }, reject);
      });
    }
    return namesIn(entry).then(function (names) {
      return { name: entry.name, inside: names };
    });
  }

  // What is already in the page's form goes along, so that it is still there afterwards.
  function keep() {
    var main = document.getElementById("archive-form");
    var into = main.elements.into;
    var keepName = main.elements.keep_name;
    // The path filled in for a folder archived before is that folder's, not the dropped one's.
    var filledIn =
      into.hasAttribute("data-of-folder") &&
      into.value === into.defaultValue &&
      keepName.checked === keepName.defaultChecked;
    Array.prototype.forEach.call(form.querySelectorAll("[data-kept]"), function (input) {
      input.remove();
    });
    var data = new FormData(main);
    if (filledIn) {
      data.set("into", "");
      data.set("keep_name", "1");
    }
    data.forEach(function (value, name) {
      if (KEPT.indexOf(name) >= 0) {
        var input = document.createElement("input");
        input.type = "hidden";
        input.name = name;
        input.value = value;
        input.setAttribute("data-kept", "");
        form.appendChild(input);
      }
    });
  }

  function send(items) {
    keep();
    form.elements.items.value = JSON.stringify(items);
    form.submit();
  }

  document.addEventListener("dragenter", function (event) {
    if (hasFiles(event)) {
      event.preventDefault();
      inside += 1;
      show(true);
    }
  });
  document.addEventListener("dragleave", function (event) {
    if (hasFiles(event)) {
      inside -= 1;
      if (inside <= 0) {
        show(false);
      }
    }
  });
  document.addEventListener("dragover", function (event) {
    if (hasFiles(event)) {
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
    }
  });
  document.addEventListener("drop", function (event) {
    if (!hasFiles(event)) {
      return;
    }
    event.preventDefault();
    show(false);
    if (sending) {
      return;
    }
    sending = true;
    // Only readable now, before the event ends.
    var entries = Array.prototype.map
      .call(event.dataTransfer.items, function (item) {
        return item.kind === "file" ? item.webkitGetAsEntry() : null;
      })
      .filter(Boolean);
    // An empty list makes IceDepot ask for the folder another way.
    Promise.all(entries.map(describe)).then(send, function () {
      send([]);
    });
  });
  // Back to this page with the Back button.
  window.addEventListener("pageshow", function () {
    sending = false;
    show(false);
  });
  Array.prototype.forEach.call(document.querySelectorAll("[data-drop-hint]"), function (hint) {
    hint.hidden = false;
  });
})();
