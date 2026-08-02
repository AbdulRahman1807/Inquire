from app.connectors.sqlalchemy_connector import SQLAlchemyConnector


class OracleConnector(SQLAlchemyConnector):
    """
    Uses SQLAlchemy's oracle+oracledb dialect.

    `oracledb` in its default "thin" mode needs no Oracle Instant Client
    installed on the host, which is what makes Oracle practical to support
    here at all -- the older cx_Oracle required a system-level client
    library and a matching architecture.

    The `database` field is read as an Oracle *service name* (the modern
    connection identifier), not a SID. Every supported version accepts one.
    """

    driver = "oracle+oracledb"

    def _excluded_schemas(self) -> set[str]:
        # Oracle ships a large set of internal accounts, and each one is a
        # "schema" to the Inspector. Without this, discovery walks tens of
        # thousands of dictionary objects and the schema context handed to
        # the model is almost entirely Oracle's own plumbing.
        return {
            "SYS",
            "SYSTEM",
            "OUTLN",
            "XDB",
            "CTXSYS",
            "MDSYS",
            "ORDSYS",
            "ORDDATA",
            "OLAPSYS",
            "WMSYS",
            "LBACSYS",
            "DVSYS",
            "AUDSYS",
            "DBSNMP",
            "APPQOSSYS",
            "GSMADMIN_INTERNAL",
            "SYSBACKUP",
            "SYSDG",
            "SYSKM",
            "SYSRAC",
            "REMOTE_SCHEDULER_AGENT",
        }
