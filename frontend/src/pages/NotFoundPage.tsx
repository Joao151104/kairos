import { Link } from "react-router";
import { Button } from "../components/ui";

export function NotFoundPage({ message = "Página não encontrada." }: { message?: string }) {
  return (
    <div className="py-24 text-center">
      <p className="text-zinc-400">{message}</p>
      <Link to="/" className="mt-6 inline-block">
        <Button>Voltar para a biblioteca</Button>
      </Link>
    </div>
  );
}
