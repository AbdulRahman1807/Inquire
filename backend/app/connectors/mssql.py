from app.connectors.sqlalchemy_connector import SQLAlchemyConnector


#: pyodbc cannot connect without being told which installed ODBC driver to
#: use, and the name is a literal string that has to match what is
#: registered on the host. 18 is the current Microsoft release; hosts with
#: only 17 installed can override via ODBC_DRIVER.
_DEFAULT_ODBC_DRIVER = "ODBC Driver 18 for SQL Server"


class MSSQLConnector(SQLAlchemyConnector):
    """
    Uses SQLAlchemy's mssql+pyodbc dialect.

    Unlike the other connectors, this one has a host-level prerequisite that
    pip cannot satisfy: the Microsoft ODBC driver must be installed on the
    machine running this service (`brew install msodbcsql18`, or the distro
    package on Linux). `pyodbc` itself is a pip install, but it is only a
    bridge to that driver. A missing driver surfaces as a clean
    UnsupportedDialectError -- see DatabaseConnectionService._run_connector.
    """

    driver = "mssql+pyodbc"

    def _excluded_schemas(self) -> set[str]:
        return {"sys", "INFORMATION_SCHEMA"}

    def _connect_query_args(self) -> dict[str, str]:
        import os

        args = {"driver": os.environ.get("ODBC_DRIVER", _DEFAULT_ODBC_DRIVER)}

        # Driver 18 defaults to Encrypt=yes and verifies the certificate,
        # so a server with a self-signed cert -- the norm for an on-premises
        # SQL Server, which is most of them -- refuses to connect at all
        # unless told otherwise. ssl_mode carries that choice rather than
        # this layer silently deciding to trust any certificate.
        if self.params.ssl_mode:
            args["Encrypt"] = "yes"
            if self.params.ssl_mode.lower() in {"trust", "trust_server_certificate"}:
                args["TrustServerCertificate"] = "yes"
        else:
            args["Encrypt"] = "no"

        return args
