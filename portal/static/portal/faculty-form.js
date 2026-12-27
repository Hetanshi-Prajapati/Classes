document.addEventListener("DOMContentLoaded", () => {
  const standards = document.querySelectorAll('input[name="standards"]');
  const subjects = document.getElementById("id_subjects");
  if (!standards.length || !subjects || !subjects.dataset.optionsUrl) {
    return;
  }

  let requestController;
  const refreshSubjects = async () => {
    if (requestController) {
      requestController.abort();
    }

    const selectedStandards = Array.from(standards)
      .filter((checkbox) => checkbox.checked)
      .map((checkbox) => checkbox.value);
    const requestStandards = selectedStandards.join(",");
    const selectedSubjects = new Set(
      Array.from(subjects.querySelectorAll('input[name="subjects"]:checked'))
        .map((checkbox) => checkbox.value),
    );
    subjects.replaceChildren();
    if (!selectedStandards.length) {
      return;
    }

    try {
      const params = new URLSearchParams();
      selectedStandards.forEach((standard) => params.append("standards", standard));
      requestController = new AbortController();
      const response = await fetch(
        `${subjects.dataset.optionsUrl}?${params}`,
        { signal: requestController.signal },
      );
      if (!response.ok) {
        throw new Error(`Subject options request failed (${response.status}).`);
      }

      const data = await response.json();
      const currentStandards = Array.from(standards)
        .filter((checkbox) => checkbox.checked)
        .map((checkbox) => checkbox.value)
        .join(",");
      if (currentStandards !== requestStandards) {
        return;
      }
      if (data.subjects.length === 0) {
        const message = document.createElement("li");
        message.textContent = "No subjects are configured for these standards.";
        subjects.append(message);
        return;
      }

      data.subjects.forEach((name) => {
        const item = document.createElement("li");
        const label = document.createElement("label");
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.name = "subjects";
        checkbox.value = name;
        checkbox.checked = selectedSubjects.has(name);
        label.append(checkbox, document.createTextNode(` ${name}`));
        item.append(label);
        subjects.append(item);
      });
    } catch (error) {
      if (error.name === "AbortError") {
        return;
      }
      console.error("Could not load subjects for the selected standards.", error);
      const message = document.createElement("li");
      message.textContent = "Subjects could not be loaded. Please try again.";
      subjects.append(message);
    }
  };

  standards.forEach((checkbox) => {
    checkbox.addEventListener("change", refreshSubjects);
  });
});
