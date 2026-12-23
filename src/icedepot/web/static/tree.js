// SPDX-License-Identifier: Apache-2.0
// The folder tree (specs/archive-browsing): a long tree starts at the folder shown, not at its
// top. Without this script the tree works the same and is scrolled by hand.
(function () {
  "use strict";

  var tree = document.querySelector(".tree");
  var current = tree && tree.querySelector("[aria-current]");
  if (!current) {
    return;
  }
  var below = current.getBoundingClientRect().top - tree.getBoundingClientRect().top;
  if (below > tree.clientHeight * 0.75) {
    tree.scrollTop = below - tree.clientHeight / 3;
  }
})();
