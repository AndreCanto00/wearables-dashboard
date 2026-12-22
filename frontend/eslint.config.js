import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";

export default [
  { ignores: ["dist"] },
  js.configs.recommended,
  {
    files: ["**/*.{js,jsx}"],
    languageOptions: { globals: globals.browser, parserOptions: { ecmaFeatures: { jsx: true } } },
    plugins: { "react-hooks": reactHooks },
    // Without a JSX plugin, ESLint does not see that components are used in markup.
    rules: { ...reactHooks.configs.recommended.rules, "no-unused-vars": ["error", { varsIgnorePattern: "^[A-Z]" }] },
  },
];
