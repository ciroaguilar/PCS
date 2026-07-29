"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const rucInput = document.querySelector("[data-customer-ruc]");
  const preview = document.getElementById("customer-preview");
  if (rucInput && preview) {
    let lastValue = "";
    const lookup = async () => {
      const ruc = rucInput.value.trim().toUpperCase();
      if (!/^[A-Z0-9]{11}$/.test(ruc) || ruc === lastValue) {
        preview.classList.remove("visible");
        return;
      }
      lastValue = ruc;
      try {
        const response = await fetch(`/api/clientes/${encodeURIComponent(ruc)}/`, {headers: {"X-Requested-With": "XMLHttpRequest"}, credentials: "same-origin"});
        if (!response.ok) throw new Error("not-found");
        const customer = await response.json();
        preview.textContent = `${customer.business_name} · ${customer.large_customer_code || "Sin COD Gran Cliente"} · ${customer.address || "Sin dirección"}`;
        preview.classList.add("visible");
      } catch (_) {
        preview.textContent = "No se encontró un cliente activo con ese RUC.";
        preview.classList.add("visible");
      }
    };
    rucInput.addEventListener("blur", lookup);
    rucInput.addEventListener("change", lookup);
  }
});

document.addEventListener("DOMContentLoaded", () => {
  const provider = document.getElementById("id_cloud_provider");
  const product = document.getElementById("id_product_code");
  const concept = document.getElementById("id_concept_code");
  if (provider && product && concept) {
    const mapping = {
      "HUAWEI CLOUD": ["537045", "1623"],
      "AWS": ["374579", "7167"],
      "AZURE": ["373752", "7164"],
      "GCP": ["537049", "1623"]
    };
    const applyMapping = () => {
      const values = mapping[provider.value];
      if (values) {
        product.value = values[0];
        concept.value = values[1];
      }
    };
    provider.addEventListener("change", applyMapping);
  }
});
