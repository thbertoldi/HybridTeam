/* Rancher Dashboard loads the versioned module and calls its default export. */
window["hybridteam-__VERSION__"] = {
  default(plugin) {
    plugin.metadata = { name: "hybridteam", version: "__VERSION__", description: "HybridTeam software factory" };
    plugin.addProduct(
      {
        name: "hybridteam",
        label: "HybridTeam",
        enable: { ifHaveType: "hybridteam.local.catalogentry" },
        resources: { store: "cluster" },
        sideBar: { icon: { name: "catalog" } },
        appHeader: { showNamespaceFilter: true }
      },
      [
        { type: "hybridteam.local.catalogentry", label: "Catalog", sideMenu: { weight: 100 } },
        { type: "api.kagent.dev.agent", label: "Agents", sideMenu: { weight: 90 },
          can: { create: false, edit: false, remove: false } }
      ]
    );
  }
};
