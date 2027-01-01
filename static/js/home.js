// Blood group chart. The server uses the same rule in can_give().
const GROUPS = ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"];
const antigens = (g) => g.replace(/[O-]/g, "").split("");
const canGive = (donor, patient) => antigens(donor).every((a) => patient.includes(a));

function show() {
  const patient = $("[name=patient_group]:checked").value;
  const donors = GROUPS.filter((g) => canGive(g, patient));
  $("#drops").innerHTML = GROUPS.map((g) => drop(g, donors.includes(g) ? "" : "off")).join("");
  $("#matchText").textContent = donors.length === GROUPS.length
    ? `${patient} patients can receive from every group`
    : `${patient} patients can receive from ${donors.join(", ")}`;
}
document.querySelectorAll("[name=patient_group]").forEach((i) => i.addEventListener("change", show));
show();
