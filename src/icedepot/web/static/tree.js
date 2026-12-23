// SPDX-License-Identifier: Apache-2.0
// The folder tree (specs/archive-browsing): a long or deep tree starts at the folder shown, and
// an arrow that got no answer says so and asks again the next time it is opened. Without this
// script the tree works the same and is scrolled by hand.
(function () {
  "use strict";

  var NO_ANSWER = "IceDepot did not answer. Check that it still runs, then load this page again.";
  var tree = document.querySelector(".tree");
  if (!tree) {
    return;
  }

  function showCurrent() {
    var current = tree.querySelector("[aria-current], label:has(:checked)");
    if (!current) {
      return;
    }
    var name = current.getBoundingClientRect();
    var box = tree.getBoundingClientRect();
    // The part of the tree in sight: a low window can cut it off.
    var height = Math.min(box.bottom, window.innerHeight) - box.top;
    if (name.bottom - box.top > height * 0.75) {
      tree.scrollTop = name.top - box.top - height / 3;
    }
    if (name.right > box.right) {
      tree.scrollLeft = name.right - box.right + 8;
    }
  }

  // A branch asks for its folders when it is opened, until it holds them.
  tree.addEventListener("htmx:beforeRequest", function (event) {
    var branch = event.target;
    if (!branch.open || branch.querySelector("ul")) {
      event.preventDefault();
    }
  });

  ["htmx:responseError", "htmx:sendError"].forEach(function (name) {
    tree.addEventListener(name, function (event) {
      var target = event.detail.target;
      var text = document.createElement("p");
      text.className = "banner";
      text.setAttribute("role", "alert");
      text.textContent = NO_ANSWER;
      target.textContent = "";
      target.appendChild(text);
      event.stopPropagation(); // the viewer would say it again
    });
  });

  showCurrent();
})();
