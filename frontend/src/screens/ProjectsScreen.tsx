import { ScreenTitle } from "../components/ScreenTitle";
import { ProjectsSection } from "./projects/ProjectsSection";
import { EditorBlocks } from "../components/EditorBlocks";

interface ProjectsScreenProps {
  initialProjectId?: number | null;
}

export function ProjectsScreen({ initialProjectId = null }: ProjectsScreenProps) {
  return (
    <div className="era-page" style={{ padding: "1rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
      <EditorBlocks screen="projects" />
      <ScreenTitle title="Проекты" description="Идея, команда, задачи и вклад — в одном месте." />
      {!initialProjectId && <>
        <button className="era-btn-primary" onClick={() => { window.location.hash = "#/ideas"; }}>Предложить идею</button>
        <div style={{ display: "flex", gap: 8 }}>
          <button style={{ flex: 1 }} onClick={() => { window.location.hash = "#/teams"; }}>Команды</button>
          <button style={{ flex: 1 }} onClick={() => { window.location.hash = "#/tasks"; }}>Задачи</button>
        </div>
      </>}
      <ProjectsSection initialProjectId={initialProjectId} />
    </div>
  );
}
