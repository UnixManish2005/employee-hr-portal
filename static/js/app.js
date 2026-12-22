/* Employee Management & HR Portal: shared front-end behaviour. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    // Success and info messages close themselves after 5 seconds; errors stay until dismissed.
    document.querySelectorAll(".alert-dismissible.auto-dismiss").forEach(function (alert) {
      setTimeout(function () {
        bootstrap.Alert.getOrCreateInstance(alert).close();
      }, 5000);
    });

    // Ask before destructive actions: <form data-confirm="Deactivate this account?">
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (!window.confirm(form.dataset.confirm)) {
          event.preventDefault();
        }
      });
    });

    // Copy-to-clipboard buttons: <button data-copy-target="#element-id">
    document.querySelectorAll("[data-copy-target]").forEach(function (button) {
      button.addEventListener("click", function () {
        var target = document.querySelector(button.dataset.copyTarget);
        if (!target || !navigator.clipboard) return;
        navigator.clipboard.writeText(target.textContent.trim()).then(function () {
          var original = button.innerHTML;
          button.innerHTML = '<i class="bi bi-check2"></i> Copied';
          setTimeout(function () { button.innerHTML = original; }, 1500);
        });
      });
    });

    // Show / hide password fields: <button data-toggle-password="#id_password">
    document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
      button.addEventListener("click", function () {
        var input = document.querySelector(button.dataset.togglePassword);
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        button.querySelector(".bi").className = show ? "bi bi-eye-slash" : "bi bi-eye";
        button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      });
    });

    // Dependent dropdown: show only designations of the chosen department.
    // <select data-filter-source="#id_department"> with <option data-department="3">
    document.querySelectorAll("select[data-filter-source]").forEach(function (target) {
      var source = document.querySelector(target.dataset.filterSource);
      if (!source) return;
      function applyFilter(resetIfHidden) {
        var chosen = source.value;
        target.querySelectorAll("option[data-department]").forEach(function (option) {
          var visible = !chosen || option.dataset.department === chosen;
          option.hidden = !visible;
          option.disabled = !visible;
        });
        var selected = target.options[target.selectedIndex];
        if (resetIfHidden && selected && selected.disabled) target.value = "";
      }
      source.addEventListener("change", function () { applyFilter(true); });
      applyFilter(false);
    });

    // Show account fields only when no existing account is being linked.
    var linkUser = document.getElementById("id_link_user");
    if (linkUser) {
      var toggleAccountFields = function () {
        document.querySelectorAll("[data-account-section]").forEach(function (section) {
          section.hidden = Boolean(linkUser.value);
        });
      };
      linkUser.addEventListener("change", toggleAccountFields);
      toggleAccountFields();
    }

    // Re-open a modal after a failed submission: <div class="modal" data-open-on-load>
    document.querySelectorAll(".modal[data-open-on-load]").forEach(function (modal) {
      bootstrap.Modal.getOrCreateInstance(modal).show();
    });

    // Leave forms: show how many working days (Mon–Fri) the chosen range covers
    var leaveStart = document.querySelector("[data-leave-range=start_date]");
    var leaveEnd = document.querySelector("[data-leave-range=end_date]");
    var leaveOutput = document.querySelector("[data-leave-days-output]");
    if (leaveStart && leaveEnd && leaveOutput) {
      var showLeaveDays = function () {
        if (!leaveStart.value || !leaveEnd.value) { leaveOutput.textContent = ""; return; }
        var day = new Date(leaveStart.value + "T00:00:00");
        var end = new Date(leaveEnd.value + "T00:00:00");
        if (end < day) { leaveOutput.textContent = "The end date is before the start date."; return; }
        var count = 0;
        while (day <= end) {
          var weekday = day.getDay();
          if (weekday !== 0 && weekday !== 6) count++;
          day.setDate(day.getDate() + 1);
        }
        leaveOutput.textContent = count === 0
          ? "These dates are all on a weekend."
          : count + " working day" + (count === 1 ? "" : "s") + " (weekends are not counted).";
      };
      leaveStart.addEventListener("change", function () {
        if (!leaveEnd.value || leaveEnd.value < leaveStart.value) leaveEnd.value = leaveStart.value;
        showLeaveDays();
      });
      leaveEnd.addEventListener("change", showLeaveDays);
      showLeaveDays();
    }

    // Prevent double submission of forms
    // Salary structure form: live monthly gross / deductions / net (display only; the server recalculates).
    var salaryForm = document.querySelector("form[data-salary-form]");
    if (salaryForm) {
      var earningNames = ["basic_salary", "house_rent_allowance", "transport_allowance", "medical_allowance", "other_allowances"];
      var deductionNames = ["provident_fund", "tax_deduction", "other_deductions"];
      var toPaise = function (name) {
        var input = salaryForm.querySelector("[name=" + name + "]");
        var value = input ? parseFloat(input.value) : 0;
        return isFinite(value) && value > 0 ? Math.round(value * 100) : 0;  // whole paise avoids float drift
      };
      var sum = function (names) { return names.reduce(function (t, n) { return t + toPaise(n); }, 0); };
      var formatINR = function (paise) {
        var negative = paise < 0;
        var text = (Math.abs(paise) / 100).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        return (negative ? "−₹" : "₹") + text;
      };
      var updateSalary = function () {
        var gross = sum(earningNames), deductions = sum(deductionNames);
        salaryForm.closest(".row").querySelector("[data-salary-gross]").textContent = formatINR(gross);
        salaryForm.closest(".row").querySelector("[data-salary-deductions]").textContent = formatINR(deductions);
        var net = salaryForm.closest(".row").querySelector("[data-salary-net]");
        net.textContent = formatINR(gross - deductions);
        net.classList.toggle("text-danger", gross - deductions < 0);
      };
      salaryForm.addEventListener("input", updateSalary);
      updateSalary();
    }

    document.querySelectorAll("form:not([data-allow-resubmit])").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (event.defaultPrevented) return;
        // Disabled buttons are not submitted, so keep the clicked button's name/value
        // (e.g. decision=approve) in a hidden field first.
        var submitter = event.submitter;
        if (submitter && submitter.name) {
          var hidden = document.createElement("input");
          hidden.type = "hidden";
          hidden.name = submitter.name;
          hidden.value = submitter.value;
          form.appendChild(hidden);
        }
        form.querySelectorAll("button[type=submit]").forEach(function (b) {
          b.disabled = true;
        });
      });
    });
  });
})();
