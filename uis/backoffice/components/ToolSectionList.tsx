"use client";

import ToolCard from "@/components/ToolCard";
import { useSession } from "@/hooks/useSession";
import { sectionsForRole } from "@/lib/tools";

// Secciones de la portada: las mismas que el menú de la cabecera, en el mismo orden y solo con las
// herramientas del rol de la cuenta (PR 7b, D6).
export default function ToolSectionList() {
  const { user } = useSession();

  return (
    <div className="flex flex-col gap-8">
      {sectionsForRole(user?.role).map((section) => {
        const headingId = `seccion-${section.name.toLowerCase()}`;
        return (
          <section key={section.name} aria-labelledby={headingId}>
            <h2 id={headingId} className="mb-3 text-lg font-semibold text-red-800 md:text-xl">
              {section.name}
            </h2>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {section.tools.map((tool) => (
                <ToolCard key={tool.href} tool={tool} />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
