import { Link } from "react-router";
import { Button } from "@/components/ui/button";

export function NotFoundPage({ message = "Página não encontrada." }: { message?: string }) {
  return (
    <div className="py-24 text-center">
      <p className="text-sm text-muted-foreground">{message}</p>
      <Button asChild variant="outline" className="mt-6">
        <Link to="/">Voltar para a biblioteca</Link>
      </Button>
    </div>
  );
}
