from srModule import Database
import sys

# 这个修改后的版本会先创建表，然后再检查，逻辑更合理

if __name__ == "__main__":
    print("Attempting to create tables......", end="")

    # 直接尝试创建表
    if Database.createTables():
        print("Success!")
        print("Checking connection with the database......", end="")

        # 创建成功后，再检查连接
        status, code, msg = Database.checkDatabase()
        if status:
            print("Connection verified. Database is ready.")
        else:
            print(f"Tables created, but connection check failed: {msg}")
            print("Please check your config.")

    else:
        print("Failed to create tables. Please check your database configuration and permissions.")
        sys.exit()