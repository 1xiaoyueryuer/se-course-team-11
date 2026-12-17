import { createApp } from "vue";
import { createPinia } from "pinia";
import ElementPlus from "element-plus";
import "element-plus/dist/index.css";

import App from "./App.vue";
import router from "./router";
import { setUnauthorizedHandler } from "./api/client";
import { useAuthStore } from "./stores/auth";
import "./styles/main.css";

const app = createApp(App);
const pinia = createPinia();

app.use(pinia);
app.use(router);
app.use(ElementPlus);

const authStore = useAuthStore(pinia);

setUnauthorizedHandler(() => {
  const hadInitializedSession = authStore.initialized;
  authStore.logout();
  if (!hadInitializedSession) {
    return;
  }
  const currentRoute = router.currentRoute.value;
  if (currentRoute.name === "login") {
    return;
  }
  const target =
    currentRoute.fullPath && currentRoute.fullPath !== "/"
      ? { name: "login", query: { redirect: currentRoute.fullPath } }
      : { name: "login" };
  void router.replace(target);
});

app.mount("#app");
