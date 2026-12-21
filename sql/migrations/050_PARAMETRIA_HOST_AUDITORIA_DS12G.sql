--
-- PostgreSQL database dump
--


-- Dumped from database version 16.16 (Debian 16.16-1.pgdg13+1)
-- Dumped by pg_dump version 16.16 (Debian 16.16-1.pgdg13+1)




--
-- Name: con_parametro_host_audit_ds12g; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.con_parametro_host_audit_ds12g (
    id bigint NOT NULL,
    operacion text NOT NULL,
    antes jsonb NOT NULL,
    despues jsonb NOT NULL,
    fecha timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    usuario text DEFAULT CURRENT_USER NOT NULL,
    CONSTRAINT con_parametro_host_audit_ds12g_operacion_check CHECK ((operacion = ANY (ARRAY['add'::text, 'edit'::text, 'remove'::text, 'reactivate'::text])))
);


--
-- Name: con_parametro_host_audit_ds12g_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.con_parametro_host_audit_ds12g ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.con_parametro_host_audit_ds12g_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: con_parametro_host_audit_ds12g con_parametro_host_audit_ds12g_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.con_parametro_host_audit_ds12g
    ADD CONSTRAINT con_parametro_host_audit_ds12g_pkey PRIMARY KEY (id);


--
-- PostgreSQL database dump complete
--
