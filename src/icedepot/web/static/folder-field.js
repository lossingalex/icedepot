// SPDX-License-Identifier: Apache-2.0
// The field for a folder of the archive (specs/archive-folders): suggests the folders that are there
// while the user types, and says below where the files will be saved. IceDepot works both out from
// the local catalog. Without this script the field is a plain one, and the review shows the folder.
(function () {
  "use strict";

  var WAIT = 120; // milliseconds without a key before asking
  var AGAIN = 1000; // milliseconds before asking again when there was no answer
  var field = document.querySelector("[data-folder-field]");
  if (!field) {
    return;
  }
  var input = field.querySelector("#into");
  var keep = field.querySelector('input[name="keep_name"]');
  var popup = field.querySelector("[data-suggestions]");
  var list = popup.querySelector("ul");
  var folder = document.getElementById("folder"); // the folder of the computer, on its page
  var filled = field.querySelector("[data-filled]");
  var asked = 0;
  var timer = 0;
  var active = -1;
  var wanted = false; // the list should be open: the user is at the field
  var offered = null;
  var touched = input.value !== "" && !input.hasAttribute("data-of-folder");
  var folderTyped = false;

  function part(name) {
    return field.querySelector("[data-" + name + "]");
  }

  function say(element, text) {
    element.textContent = text;
    element.hidden = !text;
  }

  function mark(at) {
    active = at;
    Array.prototype.forEach.call(list.children, function (option, index) {
      option.setAttribute("aria-selected", index === at ? "true" : "false");
      if (index === at) {
        option.scrollIntoView({ block: "nearest" });
      }
    });
    if (at < 0) {
      input.removeAttribute("aria-activedescendant");
    } else {
      input.setAttribute("aria-activedescendant", list.children[at].id);
    }
  }

  function open(on) {
    var shown = on && list.children.length > 0;
    popup.hidden = !shown;
    input.setAttribute("aria-expanded", shown ? "true" : "false");
    if (!shown) {
      mark(-1);
    }
  }

  function close() {
    wanted = false;
    open(false);
  }

  // The path with the typed part in bold. Only text is put in the page, never markup.
  function named(path) {
    var name = document.createElement("span");
    var typed = input.value.trim().replace(/^\/+/, "").toLowerCase();
    var at = typed ? path.toLowerCase().indexOf(typed) : -1;
    if (at < 0) {
      name.textContent = path;
      return name;
    }
    var found = document.createElement("b");
    found.textContent = path.slice(at, at + typed.length);
    name.append(path.slice(0, at), found, path.slice(at + typed.length));
    return name;
  }

  function suggest(answer) {
    list.textContent = "";
    answer.folders.forEach(function (one, index) {
      var option = document.createElement("li");
      var count = document.createElement("span");
      option.id = "into-folder-" + index;
      option.setAttribute("role", "option");
      option.setAttribute("data-path-of", one.path);
      count.className = "hint";
      count.textContent = one.files;
      option.append(named(one.path), count);
      list.appendChild(option);
    });
    say(part("more"), answer.more);
    mark(-1);
    // A list with nothing but what is typed already would only cover the line below.
    open(wanted && !(answer.folders.length === 1 && answer.folders[0].path === input.value));
  }

  function tell(answer) {
    var line = answer.line;
    part("path").hidden = !!line.problem;
    part("path").querySelector("strong").textContent = line.shown;
    part("new").hidden = !line.new;
    say(part("problem"), line.problem);
    say(part("note"), line.note);
    if (part("name")) {
      part("name").textContent = answer.name || part("name").getAttribute("data-name");
    }
    offered = line.offer;
    part("offer").hidden = !offered;
    if (offered) {
      part("offer").querySelector("p").textContent = offered.text;
      part("offer").querySelector("button").textContent = offered.button;
    }
  }

  function ask() {
    var number = (asked += 1);
    var query = new URLSearchParams({ typed: input.value, keep: keep && keep.checked ? "1" : "0" });
    if (folder) {
      query.set("folder", folder.value);
      query.set("files", document.querySelector('input[name="file"]') ? "1" : "0");
    }
    fetch(field.getAttribute("data-folder-field") + "?" + query, { credentials: "same-origin" })
      .then(function (reply) {
        return reply.ok ? reply.json() : null;
      })
      .then(function (answer) {
        if (answer && number === asked) {
          suggest(answer);
          tell(answer);
          fill(answer.before);
        }
      })
      .catch(function () {
        // IceDepot does not answer, or the dialog to choose a folder is open: Safari asks nothing
        // until it is closed. Ask again, so that the line is right once there is an answer.
        if (number === asked) {
          window.clearTimeout(timer);
          timer = window.setTimeout(ask, AGAIN);
        }
      });
  }

  function later() {
    window.clearTimeout(timer);
    timer = window.setTimeout(ask, WAIT);
  }

  function changed() {
    touched = true;
    input.removeAttribute("data-of-folder");
    if (filled) {
      filled.hidden = true;
    }
    later();
  }

  // The folder typed above was archived before: fill in where it went, unless the user chose.
  function fill(before) {
    var typed = before ? before.typed : "";
    var kept = before ? before.keep : true;
    if (touched || !folderTyped || (input.value === typed && keep.checked === kept)) {
      return;
    }
    input.value = input.defaultValue = typed;
    keep.checked = keep.defaultChecked = kept;
    input.toggleAttribute("data-of-folder", !!before);
    say(filled, before ? before.text : "");
    ask();
  }

  function choose(path) {
    input.value = path;
    close();
    input.focus();
    changed();
  }

  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", "into-folders");
  input.setAttribute("aria-expanded", "false");

  input.addEventListener("input", function () {
    wanted = true;
    changed();
  });
  input.addEventListener("click", function () {
    wanted = true;
    ask();
  });
  input.addEventListener("blur", close);
  input.addEventListener("keydown", function (event) {
    var many = list.children.length;
    if (event.isComposing) {
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (popup.hidden) {
        wanted = true;
        ask();
      } else if (event.key === "ArrowDown") {
        mark(active + 1 < many ? active + 1 : -1);
      } else {
        mark(active < 0 ? many - 1 : active - 1);
      }
    } else if (event.key === "Enter" && active >= 0) {
      event.preventDefault();
      choose(list.children[active].getAttribute("data-path-of"));
    } else if (event.key === "Escape") {
      if (!popup.hidden) {
        event.preventDefault();
      }
      close(); // also when the list is still on its way
    }
  });
  // Before the field loses the focus, which closes the list.
  popup.addEventListener("mousedown", function (event) {
    event.preventDefault();
  });
  list.addEventListener("click", function (event) {
    var option = event.target.closest("li");
    if (option) {
      choose(option.getAttribute("data-path-of"));
    }
  });
  if (keep) {
    keep.addEventListener("change", changed);
  }
  if (folder) {
    folder.addEventListener("input", function () {
      folderTyped = true;
      later();
    });
    // What was filled in for the folder typed here does not go along to another one chosen next.
    // Only what is sent changes: when the dialog is cancelled, this page stays as it is.
    input.form.addEventListener("submit", function (event) {
      if (!touched && event.submitter && event.submitter.hasAttribute("formaction")) {
        var typed = input.value;
        var kept = keep.checked;
        input.value = "";
        keep.checked = true;
        window.setTimeout(function () {
          input.value = typed;
          keep.checked = kept;
        }, 0);
      }
    });
  }
  part("offer").querySelector("button").addEventListener("click", function () {
    if (offered) {
      input.value = offered.typed;
      if (keep) {
        keep.checked = offered.keep;
      }
      changed();
    }
  });
  // Also after the Back button, which can bring back what was typed. Safari keeps the whole page
  // and, a moment later, puts a field with autocomplete="off" back to how the page came: let that be
  // what it holds now.
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      input.defaultValue = input.value;
      if (keep) {
        keep.defaultChecked = keep.checked;
      }
    }
    window.setTimeout(ask, 0);
  });
})();
