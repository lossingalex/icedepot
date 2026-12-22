// SPDX-License-Identifier: Apache-2.0
// Copy buttons: `data-copy` holds the id of the field or text to copy.
(function () {
  "use strict";

  function done(button, worked) {
    var label = button.querySelector("span") || button;
    var before = button.dataset.label || label.textContent;
    button.dataset.label = before;
    label.textContent = worked ? "Copied" : "Press Ctrl+C or Cmd+C";
    window.setTimeout(function () {
      label.textContent = before;
    }, 2500);
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("[data-copy]") : null;
    var source = button ? document.getElementById(button.dataset.copy) : null;
    if (!source) {
      return;
    }
    if (typeof source.select === "function") {
      source.select();
    }
    var text = source.value === undefined ? source.textContent : source.value;
    if (!navigator.clipboard) {
      done(button, false);
      return;
    }
    navigator.clipboard.writeText(text).then(
      function () {
        done(button, true);
      },
      function () {
        done(button, false);
      }
    );
  });
})();
