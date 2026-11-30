from scripts.monitor.model import procedure, reference
from scripts.monitor.targets import Study

from .importer import import_checkpoint


class PostgresTarget:
    def __init__(self, conn):
        self.conn = conn

    def studies(self):
        rows = self.conn.execute("""SELECT case_id,celex,com_reference,keywords,bodies
                                  FROM monitor.collection_config WHERE active ORDER BY case_id""")
        studies = {}
        for case, celex, com, terms, bodies in rows:
            words = [case]
            if com:
                ref = reference(com)
                words.extend([com, f"COM({ref.year}) {ref.number}"])
            if celex:
                words.append(celex)
            studies[case] = Study(celex, list(dict.fromkeys([*words, *terms])), bodies, com)
        return studies

    def publish(self, state):
        return import_checkpoint(self.conn, state.db)

    def configure(self, case, celex=None, com=None, terms=None, bodies=None, active=None):
        import re

        case = procedure(case)
        if celex and not re.fullmatch(r"[0-9A-Z()]+", celex):
            raise ValueError("Invalid CELEX identifier")
        if com:
            ref = reference(com)
            if ref.series != "COM":
                raise ValueError("Expected a COM identifier")
            com = ref.key
        with self.conn.transaction():
            self.conn.execute(
                "INSERT INTO monitor.legislative_case(case_id) VALUES (%s) ON CONFLICT DO NOTHING",
                (case,),
            )
            self.conn.execute(
                """INSERT INTO monitor.collection_config(case_id,celex,com_reference,keywords,bodies,active)
                VALUES (%s,%s,%s,coalesce(%s::text[],'{}'),coalesce(%s::text[],'{}'),coalesce(%s::boolean,true))
                ON CONFLICT(case_id) DO UPDATE SET celex=coalesce(excluded.celex,collection_config.celex),
                com_reference=coalesce(excluded.com_reference,collection_config.com_reference),
                keywords=coalesce(%s::text[],collection_config.keywords), bodies=coalesce(%s::text[],collection_config.bodies),
                active=coalesce(%s::boolean,collection_config.active)""",
                (case, celex, com, terms, bodies, active, terms, bodies, active),
            )
