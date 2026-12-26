// SPDX-License-Identifier: Apache-2.0
// Choosing files and folders (specs/archive-browsing): counts what is ticked, ticks a whole
// month, and ticks a range with Shift. Without this script the tick boxes and the bar work as a form.
(function () {
  "use strict";

  var bar = document.querySelector("[data-selection]");
  if (!bar) {
    return;
  }
  var boxes = Array.prototype.slice.call(document.querySelectorAll('.pick input[type="checkbox"]'));
  var label = bar.querySelector("[data-selected]");
  var last = -1;

  function size(bytes) {
    var units = ["B", "KB", "MB", "GB", "TB"];
    var unit = 0;
    while (bytes >= 1000 && unit < units.length - 1) {
      bytes /= 1000;
      unit += 1;
    }
    return (unit ? bytes.toFixed(1) : bytes) + " " + units[unit];
  }

  function ticked(list) {
    return list.filter(function (box) {
      return box.checked;
    });
  }

  function monthBoxes(button) {
    var month = button.closest(".month");
    return boxes.filter(function (box) {
      return month.contains(box);
    });
  }

  // How many of each, such as "2 folders and 3 files".
  function counted(list) {
    var folders = list.filter(function (box) {
      return box.name === "folder";
    }).length;
    var files = list.length - folders;
    var parts = [];
    if (folders) {
      parts.push(folders + (folders === 1 ? " folder" : " folders"));
    }
    if (files || !folders) {
      parts.push(files + (files === 1 ? " file" : " files"));
    }
    return parts.join(" and ");
  }

  function refresh() {
    var chosen = ticked(boxes);
    var bytes = chosen.reduce(function (sum, box) {
      return sum + Number(box.dataset.size || 0);
    }, 0);
    label.textContent = counted(chosen) + ", " + size(bytes);
    Array.prototype.forEach.call(document.querySelectorAll("[data-select-month]"), function (b) {
      var list = monthBoxes(b);
      b.textContent = ticked(list).length === list.length ? "Unselect month" : "Select month";
    });
  }

  boxes.forEach(function (box, index) {
    box.addEventListener("click", function (event) {
      if (event.shiftKey && last >= 0) {
        boxes.slice(Math.min(last, index), Math.max(last, index)).forEach(function (other) {
          other.checked = box.checked;
        });
      }
      last = index;
      refresh();
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll("[data-select-month]"), function (button) {
    button.hidden = false;
    button.addEventListener("click", function () {
      var list = monthBoxes(button);
      var all = ticked(list).length === list.length;
      list.forEach(function (box) {
        box.checked = !all;
      });
      refresh();
    });
  });

  bar.addEventListener("reset", function () {
    window.setTimeout(refresh, 0);
  });
  // The browser can bring back ticks after a reload or the Back button.
  window.addEventListener("pageshow", refresh);
  refresh();
})();
