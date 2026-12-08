#!/usr/bin/env bash
set -euo pipefail
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
cd "$scratch"

javac -version
mvn --version
echo 'class Hello { public static void main(String[] args) { System.out.println("java-ok"); } }' > Hello.java
javac Hello.java
[[ $(java Hello) == java-ok ]]

g++ --version
printf '#include <iostream>\nint main() { std::cout << "cpp-ok"; }\n' > main.cpp
cat > CMakeLists.txt <<'CMAKE'
cmake_minimum_required(VERSION 3.20)
project(sandbox_smoke LANGUAGES CXX)
add_executable(hello main.cpp)
target_compile_features(hello PRIVATE cxx_std_20)
CMAKE
cmake -S . -B build -G Ninja
cmake --build build
[[ $(./build/hello) == cpp-ok ]]

dotnet --version
dotnet new console -o csharp --no-restore
echo 'System.Console.WriteLine("csharp-ok");' > csharp/Program.cs
dotnet restore csharp --source "$scratch"
dotnet build csharp --no-restore
[[ $(dotnet run --project csharp --no-build) == csharp-ok ]]
dotnet new web -o web --no-restore
dotnet restore web --source "$scratch"
dotnet build web --no-restore
echo "PASS: JVM execution, CMake/Ninja native execution, .NET execution and ASP.NET Core build"
