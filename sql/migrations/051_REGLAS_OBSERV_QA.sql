CREATE TABLE public.con_regla_observ_qa (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 cuenta text NOT NULL CHECK (cuenta ~ '^[0-9]+$'),
 observ text NOT NULL CHECK (length(trim(observ))>0),
 celda text NOT NULL CHECK (celda ~ '^G[0-9]+$'),
 medida text NOT NULL CHECK (medida IN ('debe','haber','neto')),
 signo integer NOT NULL CHECK (signo IN (-1,1)),
 activo boolean NOT NULL DEFAULT true,
 version integer NOT NULL DEFAULT 1,
 evidencia text NOT NULL CHECK (length(trim(evidencia))>0)
);
CREATE TABLE public.con_regla_observ_audit_qa (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 antes jsonb, despues jsonb NOT NULL,
 fecha timestamptz NOT NULL DEFAULT clock_timestamp(),
 usuario text NOT NULL DEFAULT current_user
);
