import assert from "node:assert/strict";
import { indexTools, searchTools } from "../src/screens/admin/toolSearch.ts";

const tools = [
  {label:"Отчёт", group:"Команда", description:"Статистика", keywords:"проекты"},
  {label:"Отчёты", group:"Медиа", description:"Итоги", keywords:"фото"},
];
const index = indexTools(tools);
assert.deepEqual(searchTools(index, " "), tools);
assert.deepEqual(searchTools(index, "  отчет  КОМАНДА "), [tools[0]]);
assert.deepEqual(searchTools(index, "фото итог"), [tools[1]]);
assert.deepEqual(searchTools(index, "итоги проекты"), []);
assert.deepEqual(searchTools(index, "отчёт"), tools);
console.log("5 admin search checks passed");
