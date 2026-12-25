// SPDX-License-Identifier: Apache-2.0
// Sends the chosen photos to the computer (specs/phone-access): one after the other, so that a
// cut connection costs one file at most, with the progress over all of them. A file counts when
// the computer says that it arrived whole; the others can be sent again.
(function () {
  "use strict";

  var form = document.querySelector("form[data-send]");
  if (!form) {
    return;
  }
  var input = form.querySelector("#files");
  var bar = form.querySelector("progress");
  var advice = document.getElementById("originals");
  var csrf = form.querySelector('input[type="hidden"]').value;
  var sending = ""; // the number the computer gave this sending
  var chosen = [];
  var failed = [];
  var arrived = 0;
  var busy = false;

  function part(name) {
    return form.querySelector("[data-" + name + "]");
  }

  function show(name) {
    ["choose", "chosen", "sending", "failed"].forEach(function (one) {
      part(one).hidden = one !== name;
    });
    advice.hidden = name !== "choose"; // it is about what comes before
  }

  function files(count) {
    return count + (count === 1 ? " file" : " files");
  }

  function size(bytes) {
    var units = ["bytes", "KB", "MB", "GB"];
    var at = 0;
    while (bytes >= 1000 && at < units.length - 1) {
      bytes /= 1000;
      at += 1;
    }
    return (at < 2 ? Math.round(bytes) : bytes.toFixed(1)) + " " + units[at];
  }

  function total(list) {
    return list.reduce(function (sum, file) {
      return sum + file.size;
    }, 0);
  }

  // One request. `done` gets the status and the answer; status 0 is a lost connection.
  function post(address, body, progress, done) {
    var request = new XMLHttpRequest();
    request.open("POST", address);
    request.setRequestHeader("X-IceDepot-Csrf", csrf);
    if (body) {
      request.setRequestHeader("Content-Type", "application/octet-stream");
      request.upload.onprogress = function (event) {
        progress(event.loaded);
      };
    }
    request.onloadend = function () {
      if (request.status === 401) {
        busy = false; // nothing is lost by leaving this page now
        window.location.assign("/sign-in");
        return;
      }
      var answer = {};
      try {
        answer = JSON.parse(request.responseText) || {};
      } catch (error) {
        // no answer in JSON: the status says enough
      }
      done(request.status, answer);
    };
    request.send(body);
  }

  function choose() {
    if (!input.files.length) {
      return;
    }
    chosen = Array.prototype.slice.call(input.files);
    sending = "";
    arrived = 0;
    part("count").textContent = files(chosen.length) + ", " + size(total(chosen));
    show("chosen");
  }

  function finish() {
    var unsent = document.createElement("input");
    unsent.type = "hidden";
    unsent.name = "unsent";
    unsent.value = failed.length;
    form.appendChild(unsent);
    form.action = "/send/" + sending + "/done";
    form.submit();
  }

  function ended() {
    busy = false;
    if (!failed.length) {
      finish();
      return;
    }
    part("failed-text").textContent =
      files(failed.length) + " did not reach the computer" + (arrived ? ", " + files(arrived) + " did." : ".");
    var list = part("failed-list");
    list.textContent = "";
    failed.slice(0, 20).forEach(function (one) {
      var line = document.createElement("li");
      line.textContent = one.file.name + ": " + one.why;
      list.appendChild(line);
    });
    part("go-on").hidden = !arrived;
    show("failed");
  }

  function send(list) {
    var all = total(list) || 1;
    var before = 0; // bytes of the files behind us
    busy = true;
    failed = [];
    show("sending");
    bar.value = 0;

    function next(at) {
      if (at === list.length) {
        ended();
        return;
      }
      var file = list[at];
      part("progress-text").textContent = "Sending " + (at + 1) + " of " + files(list.length);
      var address =
        "/send/" + sending + "/file?name=" + encodeURIComponent(file.name) + "&size=" + file.size +
        "&modified=" + (file.lastModified || 0);
      post(address, file, function (bytes) {
        bar.value = Math.min(1, (before + bytes) / all);
      }, function (status, answer) {
        before += file.size;
        bar.value = Math.min(1, before / all);
        if (status === 200) {
          arrived += 1;
        } else {
          failed.push({ file: file, why: answer.error || "the connection was lost." });
        }
        if (status === 0) {
          // The computer cannot be reached: the others would fail the same way, one by one.
          list.slice(at + 1).forEach(function (other) {
            failed.push({ file: other, why: "not sent." });
          });
          ended();
          return;
        }
        next(at + 1);
      });
    }

    if (sending) {
      next(0);
      return;
    }
    post("/send", null, null, function (status, answer) {
      if (status === 200 && answer.id) {
        sending = answer.id;
        next(0);
        return;
      }
      failed = list.map(function (file) {
        return { file: file, why: answer.error || "the computer did not answer." };
      });
      ended();
    });
  }

  input.addEventListener("change", choose);
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!busy && chosen.length) {
      send(chosen);
    }
  });
  part("retry").addEventListener("click", function () {
    if (!busy) {
      send(failed.map(function (one) {
        return one.file;
      }));
    }
  });
  part("go-on").addEventListener("click", finish);
  window.addEventListener("beforeunload", function (event) {
    if (busy) {
      event.preventDefault();
    }
  });
  // Back from the page of a sending, some browsers show this page as it was.
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      window.location.reload();
    }
  });
  form.hidden = false;
})();
