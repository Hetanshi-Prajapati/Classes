document.addEventListener("DOMContentLoaded", () => {
  const classGroup = document.getElementById("id_class_group");
  const offerings = document.getElementById("id_offerings");

  if (!classGroup || !offerings || !offerings.dataset.optionsUrl) {
    return;
  }

  let subjectRequest;
  classGroup.addEventListener("change", async () => {
    if (subjectRequest) {
      subjectRequest.abort();
    }
    offerings.replaceChildren();
    if (!classGroup.value) {
      return;
    }

    try {
      const selectedGroupId = classGroup.value;
      const params = new URLSearchParams({ class_group: selectedGroupId });
      subjectRequest = new AbortController();
      const response = await fetch(
        `${offerings.dataset.optionsUrl}?${params}`,
        { signal: subjectRequest.signal },
      );
      if (!response.ok) {
        throw new Error(`Subject options request failed (${response.status}).`);
      }

      const data = await response.json();
      if (classGroup.value !== String(selectedGroupId)) {
        return;
      }
      if (data.subjects.length === 0) {
        const message = document.createElement("li");
        message.textContent = "No subjects are set up for this class group.";
        offerings.append(message);
        return;
      }

      data.subjects.forEach((subject) => {
        const item = document.createElement("li");
        const label = document.createElement("label");
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.name = "offerings";
        checkbox.value = subject.id;
        label.append(checkbox, document.createTextNode(` ${subject.name}`));
        item.append(label);
        offerings.append(item);
      });
    } catch (error) {
      if (error.name === "AbortError") {
        return;
      }
      console.error("Could not load subjects for the selected class group.", error);
      const message = document.createElement("li");
      message.textContent = "Subjects could not be loaded. Please try again.";
      offerings.append(message);
    }
  });
});
