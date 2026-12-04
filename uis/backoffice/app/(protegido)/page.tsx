import ToolSectionList from "@/components/ToolSectionList";

// Portada: las mismas secciones que el menú de la cabecera, en el mismo orden, con las herramientas
// del rol de la cuenta.
export default function Home() {
  return (
    <main className="px-3 py-6 md:px-4 lg:mx-auto lg:max-w-6xl lg:px-8">
      <h1 className="mb-6 text-xl font-semibold text-red-700 md:text-2xl lg:text-3xl">
        Herramientas internas
      </h1>

      <ToolSectionList />
    </main>
  );
}
