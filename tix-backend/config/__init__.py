try:
    # mysqlclient (C): Django's recommended MySQL driver. Decoding result rows in C is several times
    # cheaper than PyMySQL's pure-Python parser, which was a large share of the API's CPU per page.
    import MySQLdb  # noqa: F401
except ImportError:
    # Fallback where mysqlclient is not installed (it needs libmysqlclient headers to build).
    import pymysql

    pymysql.install_as_MySQLdb()
