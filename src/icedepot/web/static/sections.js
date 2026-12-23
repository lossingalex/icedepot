// SPDX-License-Identifier: Apache-2.0
// The titles that close a part of a folder's page (specs/archive-browsing). What the user closes
// stays closed in the next folder that holds both folders and files, so it is kept in a cookie
// that the page is made with. Without this script a title closes its part on this page only.
(function () {
  "use strict";

  var parts = Array.prototype.slice.call(document.querySelectorAll("details[data-section]"));
  if (parts.length < 2) {
    return;
  }
  parts.forEach(function (part) {
    // Not "toggle": the browser also sends it when it opens a part to show a word it found.
    part.querySelector("summary").addEventListener("click", function () {
      window.setTimeout(function () {
        var closed = parts.filter(function (one) {
          return !one.open;
        });
        var names = closed.map(function (one) {
          return one.dataset.section;
        });
        document.cookie =
          "icedepot_closed=" + names.join(".") + "; Path=/browse; SameSite=Strict";
      }, 0);
    });
  });
})();
