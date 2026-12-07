using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using System.Security.Cryptography;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Serialization;
using Mono.Cecil;
using Mono.Cecil.Cil;
using Mono.Cecil.Rocks;

using CecilAssemblyDefinition = Mono.Cecil.AssemblyDefinition;
using CecilMethodAttributes = Mono.Cecil.MethodAttributes;
using CecilMethodDefinition = Mono.Cecil.MethodDefinition;
using CecilModuleDefinition = Mono.Cecil.ModuleDefinition;
using CecilParameterAttributes = Mono.Cecil.ParameterAttributes;
using CecilTypeDefinition = Mono.Cecil.TypeDefinition;
using CecilTypeReference = Mono.Cecil.TypeReference;

namespace PatchAssemblyCSharp;

internal static class Program
{
    private const string PatchAId = "GameSettingsController/<StartLanguageIndex>d__24::MoveNext";
    private const string PatchBId = "MainMenuController/<FirstStartLanguage>d__126::MoveNext";

    private const string GameSettingsTypeName = "GameSettingsController";
    private const string StartLanguageIndexStateMachineName = "<StartLanguageIndex>d__24";
    private const string MapLanguageHelperName = "__KlfMapLanguageDisplay";
    private const string KoreanDisplayLabel = "한국어";
    private const string JapaneseKey = "Japanese";
    private const int StringComparisonOrdinalValue = 4;

    private const string MainMenuTypeName = "MainMenuController";
    private const string FirstStartLanguageStateMachineName = "<FirstStartLanguage>d__126";
    private const string IsKoreanOrJapaneseHelperName = "__KlfIsKoreanOrJapanese";
    private const int SystemLanguageJapanese = 22;
    private const int SystemLanguageKorean = 23;
    private const int JapaneseLanguageIndex = 6;

    private static readonly string[] ForbiddenAssemblyReferences =
    {
        "System.Private.CoreLib",
        "System.Runtime",
        "netstandard"
    };

    private sealed class CliOptions
    {
        public string? InputPath { get; set; }
        public string? OutputPath { get; set; }
        public string? ExpectedSha256 { get; set; }
        public string? ManagedDir { get; set; }
        public bool VerifyOnly { get; set; }
        public bool DumpIl { get; set; }
        public bool ShowHelp { get; set; }
    }

    private sealed class PatchResultJson
    {
        [JsonPropertyName("mode")]
        public string Mode { get; set; } = string.Empty;

        [JsonPropertyName("input")]
        public string Input { get; set; } = string.Empty;

        [JsonPropertyName("output")]
        public string? Output { get; set; }

        [JsonPropertyName("input_sha256")]
        public string InputSha256 { get; set; } = string.Empty;

        [JsonPropertyName("output_sha256")]
        public string? OutputSha256 { get; set; }

        [JsonPropertyName("patches_applied")]
        public List<string> PatchesApplied { get; set; } = new();

        [JsonPropertyName("verified")]
        public bool Verified { get; set; }

        [JsonPropertyName("verification")]
        public VerificationReport Verification { get; set; } = new();
    }

    private sealed class VerificationReport
    {
        [JsonPropertyName("pe_reader")]
        public PeReaderReport PeReader { get; set; } = new();

        [JsonPropertyName("cecil_reload")]
        public CecilReloadReport CecilReload { get; set; } = new();

        [JsonPropertyName("patch_a")]
        public PatchAVerificationReport PatchA { get; set; } = new();

        [JsonPropertyName("patch_b")]
        public PatchBVerificationReport PatchB { get; set; } = new();
    }

    private sealed class PeReaderReport
    {
        [JsonPropertyName("metadata_valid")]
        public bool MetadataValid { get; set; }

        [JsonPropertyName("timestamp_hex")]
        public string TimestampHex { get; set; } = string.Empty;

        [JsonPropertyName("mvid")]
        public string Mvid { get; set; } = string.Empty;

        [JsonPropertyName("methods_checked")]
        public int MethodsChecked { get; set; }

        [JsonPropertyName("il_bodies_checked")]
        public int IlBodiesChecked { get; set; }

        [JsonPropertyName("errors")]
        public int Errors { get; set; }

        [JsonPropertyName("assembly_references_count")]
        public int AssemblyReferencesCount { get; set; }

        [JsonPropertyName("forbidden_references")]
        public List<string> ForbiddenReferences { get; set; } = new();
    }

    private sealed class CecilReloadReport
    {
        [JsonPropertyName("reading_mode")]
        public string ReadingMode { get; set; } = string.Empty;

        [JsonPropertyName("types_checked")]
        public int TypesChecked { get; set; }

        [JsonPropertyName("methods_checked")]
        public int MethodsChecked { get; set; }

        [JsonPropertyName("errors")]
        public int Errors { get; set; }
    }

    private sealed class PatchAVerificationReport
    {
        [JsonPropertyName("target_method")]
        public string TargetMethod { get; set; } = string.Empty;

        [JsonPropertyName("helper_method")]
        public string HelperMethod { get; set; } = string.Empty;

        [JsonPropertyName("display_literal")]
        public string DisplayLiteral { get; set; } = string.Empty;

        [JsonPropertyName("set_text_hook_verified")]
        public bool SetTextHookVerified { get; set; }

        [JsonPropertyName("on_change_dropdown_unchanged")]
        public bool OnChangeDropdownUnchanged { get; set; }

        [JsonPropertyName("language_list_field_present")]
        public bool LanguageListFieldPresent { get; set; }

        [JsonPropertyName("stack_verified")]
        public bool StackVerified { get; set; }

        [JsonPropertyName("max_stack")]
        public int MaxStack { get; set; }

        [JsonPropertyName("computed_max_stack")]
        public int ComputedMaxStack { get; set; }

        [JsonPropertyName("helper_simulation_passed")]
        public bool HelperSimulationPassed { get; set; }

        [JsonPropertyName("target_il")]
        [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
        public List<string>? TargetIl { get; set; }

        [JsonPropertyName("helper_il")]
        [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
        public List<string>? HelperIl { get; set; }
    }

    private sealed class PatchBVerificationReport
    {
        [JsonPropertyName("target_method")]
        public string TargetMethod { get; set; } = string.Empty;

        [JsonPropertyName("helper_method")]
        public string HelperMethod { get; set; } = string.Empty;

        [JsonPropertyName("matched_languages")]
        public List<int> MatchedLanguages { get; set; } = new();

        [JsonPropertyName("target_language_key")]
        public string TargetLanguageKey { get; set; } = string.Empty;

        [JsonPropertyName("target_language_index")]
        public int TargetLanguageIndex { get; set; }

        [JsonPropertyName("branch_hook_verified")]
        public bool BranchHookVerified { get; set; }

        [JsonPropertyName("stack_verified")]
        public bool StackVerified { get; set; }

        [JsonPropertyName("max_stack")]
        public int MaxStack { get; set; }

        [JsonPropertyName("computed_max_stack")]
        public int ComputedMaxStack { get; set; }

        [JsonPropertyName("helper_simulation_passed")]
        public bool HelperSimulationPassed { get; set; }

        [JsonPropertyName("target_il")]
        [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
        public List<string>? TargetIl { get; set; }

        [JsonPropertyName("helper_il")]
        [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
        public List<string>? HelperIl { get; set; }
    }

    public static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);

        CliOptions options;
        try
        {
            options = ParseArgs(args);
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"[ERROR] Invalid arguments: {ex.Message}");
            PrintUsage(Console.Error);
            return 1;
        }

        if (options.ShowHelp)
        {
            PrintUsage(Console.Out);
            return 0;
        }

        try
        {
            if (string.IsNullOrWhiteSpace(options.InputPath))
                throw new ArgumentException("--input is required.");

            string inputFullPath = NormalizePath(options.InputPath);
            if (!File.Exists(inputFullPath))
                throw new FileNotFoundException($"Input DLL not found: {inputFullPath}", inputFullPath);

            string inputSha256 = ComputeSha256Hex(inputFullPath);
            if (!string.IsNullOrWhiteSpace(options.ExpectedSha256))
            {
                string expected = NormalizeSha256(options.ExpectedSha256);
                if (!string.Equals(inputSha256, expected, StringComparison.OrdinalIgnoreCase))
                {
                    throw new InvalidOperationException(
                        $"Input SHA-256 mismatch. Expected={expected}, Actual={inputSha256}");
                }
            }

            if (options.VerifyOnly)
            {
                VerificationReport verifyReport = VerifyPatchedAssembly(
                    inputFullPath,
                    options.ManagedDir,
                    expectedAssemblyRefs: null,
                    expectedOnChangeIl: null,
                    includeIlDump: options.DumpIl);

                var verifyOutput = new PatchResultJson
                {
                    Mode = "verify-only",
                    Input = inputFullPath,
                    Output = null,
                    InputSha256 = inputSha256,
                    OutputSha256 = null,
                    PatchesApplied = new List<string> { PatchAId, PatchBId },
                    Verified = true,
                    Verification = verifyReport
                };

                WriteJson(verifyOutput);
                return 0;
            }

            if (string.IsNullOrWhiteSpace(options.OutputPath))
                throw new ArgumentException("--output is required unless --verify-only is specified.");

            string outputFullPath = NormalizePath(options.OutputPath);
            if (PathsReferToSameFile(inputFullPath, outputFullPath))
            {
                throw new InvalidOperationException(
                    $"Refusing to overwrite input file in-place: input and output both resolve to '{inputFullPath}'.");
            }

            string managedDir = !string.IsNullOrWhiteSpace(options.ManagedDir)
                ? NormalizePath(options.ManagedDir)
                : Path.GetDirectoryName(inputFullPath)
                  ?? throw new InvalidOperationException("Cannot determine parent Managed/ directory from --input.");

            var result = PatchAndVerify(
                inputFullPath,
                outputFullPath,
                inputSha256,
                managedDir,
                options.DumpIl);

            WriteJson(result);
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine($"[ERROR] {ex.GetType().Name}: {ex.Message}");
            return 2;
        }
    }

    private static PatchResultJson PatchAndVerify(
        string inputFullPath,
        string outputFullPath,
        string inputSha256,
        string managedDir,
        bool dumpIl)
    {
        uint originalTimestamp = ReadOriginalPeTimestamp(inputFullPath);

        string? outputDir = Path.GetDirectoryName(outputFullPath);
        if (!string.IsNullOrEmpty(outputDir))
            Directory.CreateDirectory(outputDir);

        string tempOutputPath = Path.Combine(
            outputDir ?? Environment.CurrentDirectory,
            $".{Path.GetFileName(outputFullPath)}.tmp.{Environment.ProcessId}.{Guid.NewGuid():N}");

        List<string> originalAssemblyRefs;
        List<string> originalOnChangeIl;

        try
        {
            using (var resolver = new DefaultAssemblyResolver())
            {
                resolver.AddSearchDirectory(managedDir);

                var readerParams = new ReaderParameters
                {
                    AssemblyResolver = resolver,
                    ReadingMode = ReadingMode.Immediate,
                    ReadSymbols = false
                };

                using var assembly = CecilAssemblyDefinition.ReadAssembly(inputFullPath, readerParams);
                var module = assembly.MainModule;

                originalAssemblyRefs = module.AssemblyReferences
                    .Select(r => r.FullName)
                    .OrderBy(n => n, StringComparer.Ordinal)
                    .ToList();

                var gameSettingsType = FindRequiredType(module, GameSettingsTypeName);
                var onChangeMethod = FindRequiredMethod(gameSettingsType, "OnChangeValueLanguageDropdown", 0);
                originalOnChangeIl = FormatInstructionList(onChangeMethod.Body);

                ApplyPatchA(module, gameSettingsType);
                ApplyPatchB(module);

                var writerParams = new WriterParameters
                {
                    WriteSymbols = false,
                    Timestamp = originalTimestamp,
                    DeterministicMvid = true
                };

                assembly.Write(tempOutputPath, writerParams);
            }

            VerificationReport verification = VerifyPatchedAssembly(
                tempOutputPath,
                managedDir,
                originalAssemblyRefs,
                originalOnChangeIl,
                dumpIl);

            File.Move(tempOutputPath, outputFullPath, overwrite: true);
            string outputSha256 = ComputeSha256Hex(outputFullPath);

            return new PatchResultJson
            {
                Mode = "patch",
                Input = inputFullPath,
                Output = outputFullPath,
                InputSha256 = inputSha256,
                OutputSha256 = outputSha256,
                PatchesApplied = new List<string> { PatchAId, PatchBId },
                Verified = true,
                Verification = verification
            };
        }
        finally
        {
            if (File.Exists(tempOutputPath))
            {
                try { File.Delete(tempOutputPath); } catch { /* best-effort cleanup */ }
            }
        }
    }

    private static void ApplyPatchA(CecilModuleDefinition module, CecilTypeDefinition gameSettingsType)
    {
        // Guard against modifying languageList or double-patching
        if (!gameSettingsType.Fields.Any(f =>
                f.Name == "languageList" &&
                f.FieldType.FullName == "System.Collections.Generic.List`1<System.String>"))
        {
            throw new InvalidOperationException("GameSettingsController.languageList field not found with expected type.");
        }

        if (gameSettingsType.Methods.Any(m => m.Name == MapLanguageHelperName))
            throw new InvalidOperationException($"Patch A helper '{MapLanguageHelperName}' already exists (assembly already patched?).");

        var stateMachineType = gameSettingsType.NestedTypes
            .SingleOrDefault(t => t.Name == StartLanguageIndexStateMachineName)
            ?? throw new InvalidOperationException(
                $"Nested state machine '{GameSettingsTypeName}/{StartLanguageIndexStateMachineName}' not found.");

        var moveNext = FindRequiredMethod(stateMachineType, "MoveNext", 0);
        var body = moveNext.Body;

        // Verify original stack balance before modification
        ValidateMethodStack(moveNext);

        // Resolve System.String::Equals(string, string, StringComparison) from the target assembly's corelib (mscorlib),
        // NEVER from host .NET 6 System.Private.CoreLib.
        var stringTypeDef = module.TypeSystem.String.Resolve()
            ?? throw new InvalidOperationException(
                "Failed to resolve System.String from Managed/mscorlib.dll. Ensure Managed/ assemblies are present alongside --input.");

        var stringEqualsDef = stringTypeDef.Methods.SingleOrDefault(m =>
                m.Name == "Equals" &&
                m.IsStatic &&
                m.Parameters.Count == 3 &&
                m.Parameters[0].ParameterType.FullName == "System.String" &&
                m.Parameters[1].ParameterType.FullName == "System.String" &&
                m.Parameters[2].ParameterType.FullName == "System.StringComparison")
            ?? throw new InvalidOperationException("System.String::Equals(string, string, StringComparison) not found in target mscorlib.");

        var stringComparisonDef = stringTypeDef.Module.GetType("System.StringComparison")
            ?? throw new InvalidOperationException("System.StringComparison not found in target mscorlib.");
        var ordinalField = stringComparisonDef.Fields.SingleOrDefault(f => f.Name == "Ordinal" && f.HasConstant)
            ?? throw new InvalidOperationException("System.StringComparison.Ordinal constant not found.");
        if (Convert.ToInt32(ordinalField.Constant) != StringComparisonOrdinalValue)
            throw new InvalidOperationException($"Unexpected System.StringComparison.Ordinal value: {ordinalField.Constant}");

        var stringEqualsRef = module.ImportReference(stringEqualsDef);

        // Build helper:
        // private static string __KlfMapLanguageDisplay(string lang)
        // {
        //     if (string.Equals(lang, "Japanese", StringComparison.Ordinal))
        //         return "한국어";
        //     return lang;
        // }
        var helper = new CecilMethodDefinition(
            MapLanguageHelperName,
            CecilMethodAttributes.Private | CecilMethodAttributes.Static | CecilMethodAttributes.HideBySig,
            module.TypeSystem.String);
        helper.Parameters.Add(new ParameterDefinition("lang", CecilParameterAttributes.None, module.TypeSystem.String));
        helper.Body.InitLocals = false;
        helper.Body.MaxStackSize = 3;

        var hil = helper.Body.GetILProcessor();
        var retOriginal = hil.Create(OpCodes.Ldarg_0);
        hil.Append(hil.Create(OpCodes.Ldarg_0));
        hil.Append(hil.Create(OpCodes.Ldstr, JapaneseKey));
        hil.Append(hil.Create(OpCodes.Ldc_I4, StringComparisonOrdinalValue));
        hil.Append(hil.Create(OpCodes.Call, stringEqualsRef));
        hil.Append(hil.Create(OpCodes.Brfalse, retOriginal));
        hil.Append(hil.Create(OpCodes.Ldstr, KoreanDisplayLabel));
        hil.Append(hil.Create(OpCodes.Ret));
        hil.Append(retOriginal);
        hil.Append(hil.Create(OpCodes.Ret));
        helper.Body.OptimizeMacros();

        ValidateMethodStack(helper);
        gameSettingsType.Methods.Add(helper);

        // Patch MoveNext: insert `call __KlfMapLanguageDisplay` immediately before `callvirt OptionData::set_text(string)`
        body.SimplifyMacros();

        var setTextMatches = body.Instructions
            .Where(IsOptionDataSetTextCall)
            .ToList();

        if (setTextMatches.Count != 1)
        {
            throw new InvalidOperationException(
                $"Expected exactly 1 call to TMPro.TMP_Dropdown/OptionData::set_text(string) in {PatchAId}, found {setTextMatches.Count}.");
        }

        Instruction setTextInst = setTextMatches[0];
        EnsureInstructionIsNotControlFlowTarget(body, setTextInst, "OptionData::set_text");

        var il = body.GetILProcessor();
        il.InsertBefore(setTextInst, il.Create(OpCodes.Call, helper));

        body.OptimizeMacros();
        ValidateMethodStack(moveNext);
    }

    private static void ApplyPatchB(CecilModuleDefinition module)
    {
        var mainMenuType = FindRequiredType(module, MainMenuTypeName);
        if (mainMenuType.Methods.Any(m => m.Name == IsKoreanOrJapaneseHelperName))
            throw new InvalidOperationException($"Patch B helper '{IsKoreanOrJapaneseHelperName}' already exists (assembly already patched?).");

        var stateMachineType = mainMenuType.NestedTypes
            .SingleOrDefault(t => t.Name == FirstStartLanguageStateMachineName)
            ?? throw new InvalidOperationException(
                $"Nested state machine '{MainMenuTypeName}/{FirstStartLanguageStateMachineName}' not found.");

        var moveNext = FindRequiredMethod(stateMachineType, "MoveNext", 0);
        var body = moveNext.Body;

        ValidateMethodStack(moveNext);
        body.SimplifyMacros();

        var matches = new List<(int CallIndex, MethodReference GetSystemLanguageRef, Instruction NextCheckTarget)>();
        var ins = body.Instructions;

        for (int i = 0; i + 2 < ins.Count; i++)
        {
            if (!IsGetSystemLanguageCall(ins[i], out MethodReference? getSysLangRef))
                continue;

            if (!TryGetLdcI4Value(ins[i + 1], out int langConst) || langConst != SystemLanguageJapanese)
                continue;

            if (ins[i + 2].OpCode != OpCodes.Bne_Un && ins[i + 2].OpCode != OpCodes.Bne_Un_S)
                continue;

            if (ins[i + 2].Operand is not Instruction nextCheckTarget)
                continue;

            if (!VerifyJapaneseAssignBlock(ins, i + 3, nextCheckTarget))
                continue;

            matches.Add((i, getSysLangRef!, nextCheckTarget));
        }

        if (matches.Count != 1)
        {
            throw new InvalidOperationException(
                $"Expected exactly 1 Japanese systemLanguage branch in {PatchBId}, found {matches.Count}.");
        }

        var match = matches[0];
        Instruction ldcInst = ins[match.CallIndex + 1];
        Instruction bneInst = ins[match.CallIndex + 2];

        EnsureInstructionIsNotControlFlowTarget(body, ldcInst, "ldc.i4 22");
        EnsureInstructionIsNotControlFlowTarget(body, bneInst, "bne.un <nextCheck>");

        CecilTypeReference systemLanguageTypeRef = match.GetSystemLanguageRef.ReturnType;
        if (systemLanguageTypeRef.FullName != "UnityEngine.SystemLanguage")
        {
            throw new InvalidOperationException(
                $"Unexpected return type for Application::get_systemLanguage(): {systemLanguageTypeRef.FullName}");
        }

        // Verify SystemLanguage enum values from UnityEngine.CoreModule when resolvable
        var sysLangDef = systemLanguageTypeRef.Resolve();
        if (sysLangDef != null)
        {
            VerifyEnumConstant(sysLangDef, "Japanese", SystemLanguageJapanese);
            VerifyEnumConstant(sysLangDef, "Korean", SystemLanguageKorean);
        }

        // Build helper:
        // private static bool __KlfIsKoreanOrJapanese(SystemLanguage lang)
        // {
        //     return lang == (SystemLanguage)22 || lang == (SystemLanguage)23;
        // }
        var helper = new CecilMethodDefinition(
            IsKoreanOrJapaneseHelperName,
            CecilMethodAttributes.Private | CecilMethodAttributes.Static | CecilMethodAttributes.HideBySig,
            module.TypeSystem.Boolean);
        helper.Parameters.Add(new ParameterDefinition("lang", CecilParameterAttributes.None, systemLanguageTypeRef));
        helper.Body.InitLocals = false;
        helper.Body.MaxStackSize = 2;

        var hil = helper.Body.GetILProcessor();
        var retTrue = hil.Create(OpCodes.Ldc_I4_1);
        hil.Append(hil.Create(OpCodes.Ldarg_0));
        hil.Append(hil.Create(OpCodes.Ldc_I4, SystemLanguageJapanese));
        hil.Append(hil.Create(OpCodes.Beq, retTrue));
        hil.Append(hil.Create(OpCodes.Ldarg_0));
        hil.Append(hil.Create(OpCodes.Ldc_I4, SystemLanguageKorean));
        hil.Append(hil.Create(OpCodes.Ceq));
        hil.Append(hil.Create(OpCodes.Ret));
        hil.Append(retTrue);
        hil.Append(hil.Create(OpCodes.Ret));
        helper.Body.OptimizeMacros();

        ValidateMethodStack(helper);
        mainMenuType.Methods.Add(helper);

        // Mutate the two instructions in-place after `call Application::get_systemLanguage()`:
        //   ldc.i4 22           -> call __KlfIsKoreanOrJapanese(SystemLanguage)
        //   bne.un <nextCheck>  -> brfalse <nextCheck>
        ldcInst.OpCode = OpCodes.Call;
        ldcInst.Operand = helper;

        bneInst.OpCode = OpCodes.Brfalse;
        // Operand remains match.NextCheckTarget

        body.OptimizeMacros();
        ValidateMethodStack(moveNext);
    }

    private static VerificationReport VerifyPatchedAssembly(
        string dllPath,
        string? managedDir,
        List<string>? expectedAssemblyRefs,
        List<string>? expectedOnChangeIl,
        bool includeIlDump)
    {
        var report = new VerificationReport();

        // 1. Low-level PE / ECMA-335 Metadata & IL MethodBody verification via System.Reflection.Metadata.PEReader
        report.PeReader = VerifyWithPeReader(dllPath);

        // 2. Full Mono.Cecil reload and structural verification
        using var resolver = new DefaultAssemblyResolver();
        var searchDirs = new List<string>();
        string? parentDir = Path.GetDirectoryName(dllPath);
        if (!string.IsNullOrEmpty(parentDir))
        {
            resolver.AddSearchDirectory(parentDir);
            searchDirs.Add(parentDir);
        }
        if (!string.IsNullOrWhiteSpace(managedDir))
        {
            resolver.AddSearchDirectory(managedDir);
            searchDirs.Add(managedDir);
        }

        // Use Immediate mode when Unity Managed/ dependencies are co-located (also validates external custom attributes);
        // use Deferred mode for standalone patched DLL verification outside Managed/ while still loading every method body.
        bool hasManagedDependencies = searchDirs.Any(d =>
            File.Exists(Path.Combine(d, "UnityEngine.CoreModule.dll")) &&
            File.Exists(Path.Combine(d, "mscorlib.dll")));
        ReadingMode readingMode = hasManagedDependencies ? ReadingMode.Immediate : ReadingMode.Deferred;

        var readerParams = new ReaderParameters
        {
            AssemblyResolver = resolver,
            ReadingMode = readingMode,
            ReadSymbols = false
        };

        using var assembly = CecilAssemblyDefinition.ReadAssembly(dllPath, readerParams);
        var module = assembly.MainModule;

        // Verify AssemblyReferences match original (when available) and contain no host .NET 6 corelib references
        var actualRefs = module.AssemblyReferences
            .Select(r => r.FullName)
            .OrderBy(n => n, StringComparer.Ordinal)
            .ToList();

        if (expectedAssemblyRefs != null && !actualRefs.SequenceEqual(expectedAssemblyRefs, StringComparer.Ordinal))
        {
            var added = actualRefs.Except(expectedAssemblyRefs, StringComparer.Ordinal).ToList();
            var removed = expectedAssemblyRefs.Except(actualRefs, StringComparer.Ordinal).ToList();
            throw new InvalidOperationException(
                $"AssemblyReferences changed unexpectedly. Added=[{string.Join(", ", added)}], Removed=[{string.Join(", ", removed)}]");
        }

        int typesChecked = 0;
        int methodsChecked = 0;
        foreach (var type in EnumerateAllTypes(module.Types))
        {
            typesChecked++;
            foreach (var method in type.Methods)
            {
                methodsChecked++;
                if (method.HasBody)
                {
                    var body = method.Body;
                    if (body.Instructions.Count == 0)
                        throw new InvalidOperationException($"Empty IL body in method {method.FullName}");

                    var instructionSet = new HashSet<Instruction>(body.Instructions);
                    foreach (var inst in body.Instructions)
                    {
                        if (inst.Operand is Instruction target && !instructionSet.Contains(target))
                            throw new InvalidOperationException($"Dangling branch target in {method.FullName} at IL_{inst.Offset:X4}");
                        if (inst.Operand is Instruction[] targets && targets.Any(t => !instructionSet.Contains(t)))
                            throw new InvalidOperationException($"Dangling switch target in {method.FullName} at IL_{inst.Offset:X4}");
                    }

                    foreach (var eh in body.ExceptionHandlers)
                    {
                        if (eh.TryStart == null || !instructionSet.Contains(eh.TryStart))
                            throw new InvalidOperationException($"Invalid ExceptionHandler.TryStart in {method.FullName}");
                        if (eh.TryEnd != null && !instructionSet.Contains(eh.TryEnd))
                            throw new InvalidOperationException($"Invalid ExceptionHandler.TryEnd in {method.FullName}");
                        if (eh.HandlerStart == null || !instructionSet.Contains(eh.HandlerStart))
                            throw new InvalidOperationException($"Invalid ExceptionHandler.HandlerStart in {method.FullName}");
                        if (eh.HandlerEnd != null && !instructionSet.Contains(eh.HandlerEnd))
                            throw new InvalidOperationException($"Invalid ExceptionHandler.HandlerEnd in {method.FullName}");
                    }
                }
            }
        }

        report.CecilReload = new CecilReloadReport
        {
            ReadingMode = readingMode.ToString(),
            TypesChecked = typesChecked,
            MethodsChecked = methodsChecked,
            Errors = 0
        };

        // 3. Verify Patch A in reloaded assembly
        report.PatchA = VerifyPatchA(module, expectedOnChangeIl, includeIlDump);

        // 4. Verify Patch B in reloaded assembly
        report.PatchB = VerifyPatchB(module, includeIlDump);

        return report;
    }

    private static PeReaderReport VerifyWithPeReader(string dllPath)
    {
        using var stream = File.OpenRead(dllPath);
        using var peReader = new PEReader(stream);

        if (!peReader.HasMetadata)
            throw new InvalidOperationException("PE file does not contain CLI metadata.");
        if (!peReader.PEHeaders.IsDll)
            throw new InvalidOperationException("PE file is not marked as a DLL.");
        if (peReader.PEHeaders.CorHeader == null)
            throw new InvalidOperationException("PE file does not have a valid COR header.");

        MetadataReader mdReader = peReader.GetMetadataReader();
        Guid mvid = mdReader.GetGuid(mdReader.GetModuleDefinition().Mvid);
        uint timestamp = unchecked((uint)peReader.PEHeaders.CoffHeader.TimeDateStamp);

        var refNames = new List<string>();
        foreach (var handle in mdReader.AssemblyReferences)
        {
            var asmRef = mdReader.GetAssemblyReference(handle);
            refNames.Add(mdReader.GetString(asmRef.Name));
        }

        var forbiddenFound = refNames
            .Where(name => ForbiddenAssemblyReferences.Contains(name, StringComparer.OrdinalIgnoreCase))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .ToList();

        if (forbiddenFound.Count > 0)
        {
            throw new InvalidOperationException(
                $"Patched DLL contains forbidden host runtime reference(s): {string.Join(", ", forbiddenFound)}");
        }

        if (!refNames.Contains("mscorlib", StringComparer.Ordinal))
            throw new InvalidOperationException("Patched DLL is missing mscorlib assembly reference.");

        // Touch all TypeDefinitions and FieldDefinitions to verify metadata table integrity
        foreach (var typeHandle in mdReader.TypeDefinitions)
        {
            var td = mdReader.GetTypeDefinition(typeHandle);
            _ = mdReader.GetString(td.Name);
            _ = mdReader.GetString(td.Namespace);
        }

        foreach (var fieldHandle in mdReader.FieldDefinitions)
        {
            var fd = mdReader.GetFieldDefinition(fieldHandle);
            _ = mdReader.GetString(fd.Name);
            _ = mdReader.GetBlobBytes(fd.Signature);
        }

        int methodsChecked = 0;
        int ilBodiesChecked = 0;

        foreach (var methodHandle in mdReader.MethodDefinitions)
        {
            methodsChecked++;
            var md = mdReader.GetMethodDefinition(methodHandle);
            _ = mdReader.GetString(md.Name);
            _ = mdReader.GetBlobBytes(md.Signature);

            int rva = md.RelativeVirtualAddress;
            bool isIl = (md.ImplAttributes & System.Reflection.MethodImplAttributes.CodeTypeMask) ==
                        System.Reflection.MethodImplAttributes.IL;
            if (rva != 0 && isIl)
            {
                MethodBodyBlock bodyBlock = peReader.GetMethodBody(rva);
                byte[] ilBytes = bodyBlock.GetILBytes()
                    ?? throw new InvalidOperationException($"Null IL bytes for method token 0x{MetadataTokens.GetToken(methodHandle):X8}");
                if (ilBytes.Length == 0)
                    throw new InvalidOperationException($"Zero-length IL body for method token 0x{MetadataTokens.GetToken(methodHandle):X8}");
                if (bodyBlock.MaxStack < 0)
                    throw new InvalidOperationException($"Negative MaxStack for method token 0x{MetadataTokens.GetToken(methodHandle):X8}");

                if (!bodyBlock.LocalSignature.IsNil)
                {
                    var localSig = mdReader.GetStandaloneSignature(bodyBlock.LocalSignature);
                    _ = mdReader.GetBlobBytes(localSig.Signature);
                }

                foreach (var region in bodyBlock.ExceptionRegions)
                {
                    if (region.TryOffset < 0 || region.TryLength < 0 || region.TryOffset + region.TryLength > ilBytes.Length)
                        throw new InvalidOperationException($"Out-of-bounds Try region in method token 0x{MetadataTokens.GetToken(methodHandle):X8}");
                    if (region.HandlerOffset < 0 || region.HandlerLength < 0 || region.HandlerOffset + region.HandlerLength > ilBytes.Length)
                        throw new InvalidOperationException($"Out-of-bounds Handler region in method token 0x{MetadataTokens.GetToken(methodHandle):X8}");
                }

                ilBodiesChecked++;
            }
        }

        return new PeReaderReport
        {
            MetadataValid = true,
            TimestampHex = $"0x{timestamp:X8}",
            Mvid = mvid.ToString(),
            MethodsChecked = methodsChecked,
            IlBodiesChecked = ilBodiesChecked,
            Errors = 0,
            AssemblyReferencesCount = refNames.Count,
            ForbiddenReferences = forbiddenFound
        };
    }

    private static PatchAVerificationReport VerifyPatchA(
        CecilModuleDefinition module,
        List<string>? expectedOnChangeIl,
        bool includeIlDump)
    {
        var gameSettingsType = FindRequiredType(module, GameSettingsTypeName);

        bool hasLanguageList = gameSettingsType.Fields.Any(f =>
            f.Name == "languageList" &&
            f.FieldType.FullName == "System.Collections.Generic.List`1<System.String>");
        if (!hasLanguageList)
            throw new InvalidOperationException("Verification failed (Patch A): GameSettingsController.languageList missing.");

        // Verify OnChangeValueLanguageDropdown is completely untouched
        var onChange = FindRequiredMethod(gameSettingsType, "OnChangeValueLanguageDropdown", 0);
        VerifyOnChangeValueLanguageDropdownUnchanged(onChange, expectedOnChangeIl);

        // Verify helper method
        var helper = FindRequiredMethod(gameSettingsType, MapLanguageHelperName, 1);
        if (!helper.IsPrivate || !helper.IsStatic ||
            helper.ReturnType.FullName != "System.String" ||
            helper.Parameters[0].ParameterType.FullName != "System.String")
        {
            throw new InvalidOperationException($"Verification failed (Patch A): helper signature mismatch: {helper.FullName}");
        }

        ValidateMethodStack(helper);
        VerifyMapLanguageHelperBehavior(helper);

        // Verify MoveNext hook
        var stateMachineType = gameSettingsType.NestedTypes
            .SingleOrDefault(t => t.Name == StartLanguageIndexStateMachineName)
            ?? throw new InvalidOperationException($"Verification failed (Patch A): nested type '{StartLanguageIndexStateMachineName}' missing.");

        var moveNext = FindRequiredMethod(stateMachineType, "MoveNext", 0);
        int computedMaxStack = ValidateMethodStack(moveNext);

        var ins = moveNext.Body.Instructions;
        var setTextIndices = new List<int>();
        for (int i = 0; i < ins.Count; i++)
        {
            if (IsOptionDataSetTextCall(ins[i]))
                setTextIndices.Add(i);
        }

        if (setTextIndices.Count != 1)
            throw new InvalidOperationException($"Verification failed (Patch A): expected 1 OptionData::set_text call, found {setTextIndices.Count}.");

        int idx = setTextIndices[0];
        if (idx == 0 ||
            ins[idx - 1].OpCode != OpCodes.Call ||
            ins[idx - 1].Operand is not MethodReference prevMr ||
            prevMr.FullName != helper.FullName)
        {
            throw new InvalidOperationException(
                $"Verification failed (Patch A): instruction immediately before OptionData::set_text is not call {helper.FullName}.");
        }

        if (moveNext.Body.ExceptionHandlers.Count != 1 ||
            moveNext.Body.ExceptionHandlers[0].HandlerType != ExceptionHandlerType.Finally)
        {
            throw new InvalidOperationException("Verification failed (Patch A): expected 1 Finally exception handler in MoveNext.");
        }

        var eh = moveNext.Body.ExceptionHandlers[0];
        int hookOffset = ins[idx - 1].Offset;
        if (hookOffset < eh.TryStart.Offset || hookOffset >= eh.TryEnd.Offset)
            throw new InvalidOperationException("Verification failed (Patch A): inserted call is outside Finally Try block.");

        return new PatchAVerificationReport
        {
            TargetMethod = moveNext.FullName,
            HelperMethod = helper.FullName,
            DisplayLiteral = KoreanDisplayLabel,
            SetTextHookVerified = true,
            OnChangeDropdownUnchanged = true,
            LanguageListFieldPresent = true,
            StackVerified = true,
            MaxStack = moveNext.Body.MaxStackSize,
            ComputedMaxStack = computedMaxStack,
            HelperSimulationPassed = true,
            TargetIl = includeIlDump ? FormatInstructionList(moveNext.Body) : null,
            HelperIl = includeIlDump ? FormatInstructionList(helper.Body) : null
        };
    }

    private static PatchBVerificationReport VerifyPatchB(CecilModuleDefinition module, bool includeIlDump)
    {
        var mainMenuType = FindRequiredType(module, MainMenuTypeName);
        var helper = FindRequiredMethod(mainMenuType, IsKoreanOrJapaneseHelperName, 1);

        if (!helper.IsPrivate || !helper.IsStatic ||
            helper.ReturnType.FullName != "System.Boolean" ||
            helper.Parameters[0].ParameterType.FullName != "UnityEngine.SystemLanguage")
        {
            throw new InvalidOperationException($"Verification failed (Patch B): helper signature mismatch: {helper.FullName}");
        }

        ValidateMethodStack(helper);
        VerifyIsKoreanOrJapaneseHelperBehavior(helper);

        var stateMachineType = mainMenuType.NestedTypes
            .SingleOrDefault(t => t.Name == FirstStartLanguageStateMachineName)
            ?? throw new InvalidOperationException($"Verification failed (Patch B): nested type '{FirstStartLanguageStateMachineName}' missing.");

        var moveNext = FindRequiredMethod(stateMachineType, "MoveNext", 0);
        int computedMaxStack = ValidateMethodStack(moveNext);

        var ins = moveNext.Body.Instructions;
        var helperCallIndices = new List<int>();
        for (int i = 0; i < ins.Count; i++)
        {
            if (ins[i].OpCode == OpCodes.Call &&
                ins[i].Operand is MethodReference mr &&
                mr.FullName == helper.FullName)
            {
                helperCallIndices.Add(i);
            }
        }

        if (helperCallIndices.Count != 1)
        {
            throw new InvalidOperationException(
                $"Verification failed (Patch B): expected 1 call to {helper.FullName} in MoveNext, found {helperCallIndices.Count}.");
        }

        int callIdx = helperCallIndices[0];
        if (callIdx == 0 || !IsGetSystemLanguageCall(ins[callIdx - 1], out _))
        {
            throw new InvalidOperationException(
                "Verification failed (Patch B): helper call is not immediately preceded by Application::get_systemLanguage().");
        }

        if (callIdx + 1 >= ins.Count ||
            (ins[callIdx + 1].OpCode != OpCodes.Brfalse && ins[callIdx + 1].OpCode != OpCodes.Brfalse_S) ||
            ins[callIdx + 1].Operand is not Instruction nextCheckTarget)
        {
            throw new InvalidOperationException(
                "Verification failed (Patch B): helper call is not immediately followed by brfalse/brfalse.s.");
        }

        if (!VerifyJapaneseAssignBlock(ins, callIdx + 2, nextCheckTarget))
        {
            throw new InvalidOperationException(
                "Verification failed (Patch B): fall-through block does not set <language>5__2=\"Japanese\" and <index>5__3=6.");
        }

        // Ensure no stale direct ldc.i4 22 check remains after get_systemLanguage()
        for (int i = 0; i + 1 < ins.Count; i++)
        {
            if (IsGetSystemLanguageCall(ins[i], out _) &&
                TryGetLdcI4Value(ins[i + 1], out int v) &&
                v == SystemLanguageJapanese)
            {
                throw new InvalidOperationException(
                    "Verification failed (Patch B): unpatched direct comparison against SystemLanguage.Japanese (22) still exists.");
            }
        }

        return new PatchBVerificationReport
        {
            TargetMethod = moveNext.FullName,
            HelperMethod = helper.FullName,
            MatchedLanguages = new List<int> { SystemLanguageJapanese, SystemLanguageKorean },
            TargetLanguageKey = JapaneseKey,
            TargetLanguageIndex = JapaneseLanguageIndex,
            BranchHookVerified = true,
            StackVerified = true,
            MaxStack = moveNext.Body.MaxStackSize,
            ComputedMaxStack = computedMaxStack,
            HelperSimulationPassed = true,
            TargetIl = includeIlDump ? FormatInstructionList(moveNext.Body) : null,
            HelperIl = includeIlDump ? FormatInstructionList(helper.Body) : null
        };
    }

    private static void VerifyOnChangeValueLanguageDropdownUnchanged(
        CecilMethodDefinition onChange,
        List<string>? expectedOnChangeIl)
    {
        var actualIl = FormatInstructionList(onChange.Body);
        if (expectedOnChangeIl != null && !actualIl.SequenceEqual(expectedOnChangeIl, StringComparer.Ordinal))
            throw new InvalidOperationException("Verification failed (Patch A): OnChangeValueLanguageDropdown IL changed!");

        var ins = onChange.Body.Instructions;
        foreach (var inst in ins)
        {
            if (inst.Operand is string s && s == KoreanDisplayLabel)
                throw new InvalidOperationException("Verification failed (Patch A): OnChangeValueLanguageDropdown contains unexpected Korean literal.");
            if (inst.Operand is MethodReference mr && mr.Name == MapLanguageHelperName)
                throw new InvalidOperationException("Verification failed (Patch A): OnChangeValueLanguageDropdown unexpectedly calls display mapper.");
        }

        // Also validate canonical structure when running --verify-only without original baseline
        bool readsLanguageListItem = ins.Any(i =>
            i.OpCode == OpCodes.Callvirt &&
            i.Operand is MethodReference mr &&
            mr.DeclaringType.FullName == "System.Collections.Generic.List`1<System.String>" &&
            mr.Name == "get_Item");
        bool callsSelectLanguage = ins.Any(i =>
            i.OpCode == OpCodes.Callvirt &&
            i.Operand is MethodReference mr &&
            mr.FullName == "System.Void MainMenuController::SelectLanguage(System.String)");
        bool savesLanguageIndex = ins.Any(i =>
            i.OpCode == OpCodes.Ldstr &&
            i.Operand is string s &&
            s == "LanguageIndex");

        if (ins.Count != 17 || !readsLanguageListItem || !callsSelectLanguage || !savesLanguageIndex)
        {
            throw new InvalidOperationException(
                $"Verification failed (Patch A): OnChangeValueLanguageDropdown structure unexpected (count={ins.Count}).");
        }
    }

    private static void VerifyMapLanguageHelperBehavior(CecilMethodDefinition helper)
    {
        var ins = helper.Body.Instructions;
        bool hasEqualsOrdinalCall = false;
        for (int i = 0; i < ins.Count; i++)
        {
            if (ins[i].OpCode == OpCodes.Call &&
                ins[i].Operand is MethodReference mr &&
                mr.FullName == "System.Boolean System.String::Equals(System.String,System.String,System.StringComparison)")
            {
                if (mr.DeclaringType.Scope.Name != "mscorlib")
                {
                    throw new InvalidOperationException(
                        $"Verification failed (Patch A): String.Equals scope is '{mr.DeclaringType.Scope.Name}', expected 'mscorlib'.");
                }
                hasEqualsOrdinalCall = true;
            }
        }

        if (!hasEqualsOrdinalCall)
            throw new InvalidOperationException("Verification failed (Patch A): helper does not call mscorlib String.Equals(string, string, StringComparison).");

        bool hasKoreanLiteral = ins.Any(i => i.OpCode == OpCodes.Ldstr && i.Operand is string s && s == KoreanDisplayLabel);
        bool hasJapaneseLiteral = ins.Any(i => i.OpCode == OpCodes.Ldstr && i.Operand is string s && s == JapaneseKey);
        if (!hasKoreanLiteral || !hasJapaneseLiteral)
            throw new InvalidOperationException("Verification failed (Patch A): helper is missing required string literal(s).");

        // Symbolically execute the helper IL for representative inputs
        string? Simulate(string? arg0)
        {
            var stack = new Stack<object?>();
            int pc = 0;
            var offsetToIndex = BuildOffsetMap(ins);

            for (int step = 0; step < 64; step++)
            {
                var inst = ins[pc];
                switch (inst.OpCode.Code)
                {
                    case Code.Ldarg_0:
                    case Code.Ldarg_S:
                    case Code.Ldarg:
                        stack.Push(arg0);
                        pc++;
                        break;
                    case Code.Ldstr:
                        stack.Push((string)inst.Operand);
                        pc++;
                        break;
                    case Code.Ldc_I4:
                    case Code.Ldc_I4_S:
                    case Code.Ldc_I4_0:
                    case Code.Ldc_I4_1:
                    case Code.Ldc_I4_2:
                    case Code.Ldc_I4_3:
                    case Code.Ldc_I4_4:
                    case Code.Ldc_I4_5:
                    case Code.Ldc_I4_6:
                    case Code.Ldc_I4_7:
                    case Code.Ldc_I4_8:
                    case Code.Ldc_I4_M1:
                        TryGetLdcI4Value(inst, out int iv);
                        stack.Push(iv);
                        pc++;
                        break;
                    case Code.Call:
                    {
                        var mr = (MethodReference)inst.Operand;
                        if (mr.FullName != "System.Boolean System.String::Equals(System.String,System.String,System.StringComparison)")
                            throw new InvalidOperationException($"Unexpected call in Patch A helper: {mr.FullName}");
                        int cmp = (int)stack.Pop()!;
                        string? b = (string?)stack.Pop();
                        string? a = (string?)stack.Pop();
                        stack.Push(string.Equals(a, b, (StringComparison)cmp) ? 1 : 0);
                        pc++;
                        break;
                    }
                    case Code.Brfalse:
                    case Code.Brfalse_S:
                    {
                        int cond = (int)stack.Pop()!;
                        pc = cond == 0 ? offsetToIndex[((Instruction)inst.Operand).Offset] : pc + 1;
                        break;
                    }
                    case Code.Brtrue:
                    case Code.Brtrue_S:
                    {
                        int cond = (int)stack.Pop()!;
                        pc = cond != 0 ? offsetToIndex[((Instruction)inst.Operand).Offset] : pc + 1;
                        break;
                    }
                    case Code.Br:
                    case Code.Br_S:
                        pc = offsetToIndex[((Instruction)inst.Operand).Offset];
                        break;
                    case Code.Ret:
                        if (stack.Count != 1)
                            throw new InvalidOperationException($"Patch A helper ret with stack count {stack.Count}.");
                        return (string?)stack.Pop();
                    default:
                        throw new InvalidOperationException($"Unexpected opcode in Patch A helper simulation: {inst.OpCode}");
                }
            }

            throw new InvalidOperationException("Patch A helper simulation did not terminate.");
        }

        if (Simulate("Japanese") != KoreanDisplayLabel)
            throw new InvalidOperationException("Patch A helper failed simulation for 'Japanese'.");
        if (Simulate("English") != "English")
            throw new InvalidOperationException("Patch A helper failed simulation for 'English'.");
        if (Simulate("japanese") != "japanese")
            throw new InvalidOperationException("Patch A helper failed Ordinal case-sensitivity check for 'japanese'.");
        if (Simulate(null) != null)
            throw new InvalidOperationException("Patch A helper failed null safety check.");
    }

    private static void VerifyIsKoreanOrJapaneseHelperBehavior(CecilMethodDefinition helper)
    {
        var ins = helper.Body.Instructions;
        bool has22 = ins.Any(i => TryGetLdcI4Value(i, out int v) && v == SystemLanguageJapanese);
        bool has23 = ins.Any(i => TryGetLdcI4Value(i, out int v) && v == SystemLanguageKorean);
        if (!has22 || !has23)
            throw new InvalidOperationException("Verification failed (Patch B): helper does not reference both 22 (Japanese) and 23 (Korean).");

        bool Simulate(int arg0)
        {
            var stack = new Stack<int>();
            int pc = 0;
            var offsetToIndex = BuildOffsetMap(ins);

            for (int step = 0; step < 64; step++)
            {
                var inst = ins[pc];
                switch (inst.OpCode.Code)
                {
                    case Code.Ldarg_0:
                    case Code.Ldarg_S:
                    case Code.Ldarg:
                        stack.Push(arg0);
                        pc++;
                        break;
                    case Code.Ldc_I4:
                    case Code.Ldc_I4_S:
                    case Code.Ldc_I4_0:
                    case Code.Ldc_I4_1:
                    case Code.Ldc_I4_2:
                    case Code.Ldc_I4_3:
                    case Code.Ldc_I4_4:
                    case Code.Ldc_I4_5:
                    case Code.Ldc_I4_6:
                    case Code.Ldc_I4_7:
                    case Code.Ldc_I4_8:
                    case Code.Ldc_I4_M1:
                        TryGetLdcI4Value(inst, out int iv);
                        stack.Push(iv);
                        pc++;
                        break;
                    case Code.Beq:
                    case Code.Beq_S:
                    {
                        int b = stack.Pop();
                        int a = stack.Pop();
                        pc = a == b ? offsetToIndex[((Instruction)inst.Operand).Offset] : pc + 1;
                        break;
                    }
                    case Code.Bne_Un:
                    case Code.Bne_Un_S:
                    {
                        int b = stack.Pop();
                        int a = stack.Pop();
                        pc = a != b ? offsetToIndex[((Instruction)inst.Operand).Offset] : pc + 1;
                        break;
                    }
                    case Code.Ceq:
                    {
                        int b = stack.Pop();
                        int a = stack.Pop();
                        stack.Push(a == b ? 1 : 0);
                        pc++;
                        break;
                    }
                    case Code.Or:
                    {
                        int b = stack.Pop();
                        int a = stack.Pop();
                        stack.Push(a | b);
                        pc++;
                        break;
                    }
                    case Code.Br:
                    case Code.Br_S:
                        pc = offsetToIndex[((Instruction)inst.Operand).Offset];
                        break;
                    case Code.Ret:
                        if (stack.Count != 1)
                            throw new InvalidOperationException($"Patch B helper ret with stack count {stack.Count}.");
                        return stack.Pop() != 0;
                    default:
                        throw new InvalidOperationException($"Unexpected opcode in Patch B helper simulation: {inst.OpCode}");
                }
            }

            throw new InvalidOperationException("Patch B helper simulation did not terminate.");
        }

        if (!Simulate(SystemLanguageJapanese))
            throw new InvalidOperationException("Patch B helper returned false for SystemLanguage.Japanese (22).");
        if (!Simulate(SystemLanguageKorean))
            throw new InvalidOperationException("Patch B helper returned false for SystemLanguage.Korean (23).");

        int[] otherLanguages = { 0, 6, 10, 14, 15, 21, 24, 28, 30, 34, 40, 41, -1 };
        foreach (int lang in otherLanguages)
        {
            if (Simulate(lang))
                throw new InvalidOperationException($"Patch B helper unexpectedly returned true for SystemLanguage value {lang}.");
        }
    }

    private static bool VerifyJapaneseAssignBlock(
        Mono.Collections.Generic.Collection<Instruction> instructions,
        int startIndex,
        Instruction nextCheckTarget)
    {
        bool setsJapaneseLanguage = false;
        bool setsIndex6 = false;

        for (int j = startIndex; j < instructions.Count; j++)
        {
            if (ReferenceEquals(instructions[j], nextCheckTarget))
                break;

            if (instructions[j].OpCode == OpCodes.Ldstr &&
                instructions[j].Operand is string s &&
                s == JapaneseKey &&
                j + 1 < instructions.Count &&
                instructions[j + 1].OpCode == OpCodes.Stfld &&
                instructions[j + 1].Operand is FieldReference langFld &&
                langFld.Name == "<language>5__2")
            {
                setsJapaneseLanguage = true;
            }

            if (TryGetLdcI4Value(instructions[j], out int idxVal) &&
                idxVal == JapaneseLanguageIndex &&
                j + 1 < instructions.Count &&
                instructions[j + 1].OpCode == OpCodes.Stfld &&
                instructions[j + 1].Operand is FieldReference idxFld &&
                idxFld.Name == "<index>5__3")
            {
                setsIndex6 = true;
            }
        }

        return setsJapaneseLanguage && setsIndex6;
    }

    private static int ValidateMethodStack(CecilMethodDefinition method)
    {
        var body = method.Body;
        var ins = body.Instructions;
        if (ins.Count == 0)
            throw new InvalidOperationException($"Method {method.FullName} has empty body.");

        var indexByInst = new Dictionary<Instruction, int>(ins.Count);
        for (int i = 0; i < ins.Count; i++)
            indexByInst[ins[i]] = i;

        var knownDepth = new int?[ins.Count];
        var queue = new Queue<(int Index, int Depth)>();

        void Enqueue(int index, int depth)
        {
            if (index < 0 || index >= ins.Count)
                throw new InvalidOperationException($"Control flow out of range in {method.FullName}: index {index}");
            if (depth < 0)
                throw new InvalidOperationException($"Stack underflow in {method.FullName} at IL_{ins[index].Offset:X4} (depth={depth})");
            if (knownDepth[index].HasValue)
            {
                if (knownDepth[index]!.Value != depth)
                {
                    throw new InvalidOperationException(
                        $"Inconsistent stack depth in {method.FullName} at IL_{ins[index].Offset:X4}: {knownDepth[index]!.Value} vs {depth}");
                }
                return;
            }
            knownDepth[index] = depth;
            queue.Enqueue((index, depth));
        }

        Enqueue(0, 0);
        foreach (var eh in body.ExceptionHandlers)
        {
            int entryDepth = eh.HandlerType == ExceptionHandlerType.Catch || eh.HandlerType == ExceptionHandlerType.Filter ? 1 : 0;
            Enqueue(indexByInst[eh.HandlerStart], entryDepth);
            if (eh.FilterStart != null)
                Enqueue(indexByInst[eh.FilterStart], 1);
        }

        int maxObserved = 0;
        bool hasReturnValue = method.ReturnType.FullName != "System.Void";

        while (queue.Count > 0)
        {
            var (idx, depth) = queue.Dequeue();
            if (depth > maxObserved)
                maxObserved = depth;

            var inst = ins[idx];
            var op = inst.OpCode;

            int pop = ComputePopCount(inst, hasReturnValue);
            int push = ComputePushCount(inst);

            int afterPop = depth - pop;
            if (afterPop < 0)
            {
                throw new InvalidOperationException(
                    $"Stack underflow at {method.FullName} IL_{inst.Offset:X4} ({op}): depth={depth}, pop={pop}");
            }

            int nextDepth = afterPop + push;
            if (nextDepth > maxObserved)
                maxObserved = nextDepth;

            if (op.Code == Code.Leave || op.Code == Code.Leave_S)
            {
                Enqueue(indexByInst[(Instruction)inst.Operand], 0);
                continue;
            }

            if (op.Code == Code.Ret)
            {
                if (nextDepth != 0)
                {
                    throw new InvalidOperationException(
                        $"Non-empty stack on ret at {method.FullName} IL_{inst.Offset:X4}: remaining={nextDepth}");
                }
                continue;
            }

            if (op.Code == Code.Endfinally || op.Code == Code.Throw || op.Code == Code.Rethrow)
                continue;

            switch (op.FlowControl)
            {
                case FlowControl.Branch:
                    Enqueue(indexByInst[(Instruction)inst.Operand], nextDepth);
                    break;
                case FlowControl.Cond_Branch:
                    if (inst.Operand is Instruction target)
                    {
                        Enqueue(indexByInst[target], nextDepth);
                    }
                    else if (inst.Operand is Instruction[] targets)
                    {
                        foreach (var t in targets)
                            Enqueue(indexByInst[t], nextDepth);
                    }
                    Enqueue(idx + 1, nextDepth);
                    break;
                case FlowControl.Next:
                case FlowControl.Call:
                case FlowControl.Meta:
                case FlowControl.Break:
                    Enqueue(idx + 1, nextDepth);
                    break;
                case FlowControl.Return:
                case FlowControl.Throw:
                    break;
                default:
                    throw new InvalidOperationException($"Unsupported FlowControl {op.FlowControl} at {method.FullName} IL_{inst.Offset:X4}");
            }
        }

        if (maxObserved > body.MaxStackSize)
        {
            throw new InvalidOperationException(
                $"Computed max stack ({maxObserved}) exceeds declared MaxStackSize ({body.MaxStackSize}) in {method.FullName}.");
        }

        return maxObserved;
    }

    private static int ComputePopCount(Instruction inst, bool methodHasReturnValue)
    {
        var op = inst.OpCode;
        switch (op.StackBehaviourPop)
        {
            case StackBehaviour.Pop0:
                return 0;
            case StackBehaviour.Pop1:
            case StackBehaviour.Popi:
            case StackBehaviour.Popref:
                return 1;
            case StackBehaviour.Pop1_pop1:
            case StackBehaviour.Popi_pop1:
            case StackBehaviour.Popi_popi:
            case StackBehaviour.Popi_popi8:
            case StackBehaviour.Popi_popr4:
            case StackBehaviour.Popi_popr8:
            case StackBehaviour.Popref_pop1:
            case StackBehaviour.Popref_popi:
                return 2;
            case StackBehaviour.Popi_popi_popi:
            case StackBehaviour.Popref_popi_popi:
            case StackBehaviour.Popref_popi_popi8:
            case StackBehaviour.Popref_popi_popr4:
            case StackBehaviour.Popref_popi_popr8:
            case StackBehaviour.Popref_popi_popref:
                return 3;
            case StackBehaviour.PopAll:
                return 0;
            case StackBehaviour.Varpop:
                if (op.Code == Code.Ret)
                    return methodHasReturnValue ? 1 : 0;
                if (inst.Operand is IMethodSignature sig)
                {
                    int count = sig.Parameters.Count;
                    if (op.Code != Code.Newobj && sig.HasThis)
                        count++;
                    return count;
                }
                throw new InvalidOperationException($"Cannot compute Varpop for {op} with operand {inst.Operand}");
            default:
                throw new InvalidOperationException($"Unhandled StackBehaviourPop {op.StackBehaviourPop} for {op}");
        }
    }

    private static int ComputePushCount(Instruction inst)
    {
        var op = inst.OpCode;
        switch (op.StackBehaviourPush)
        {
            case StackBehaviour.Push0:
                return 0;
            case StackBehaviour.Push1:
            case StackBehaviour.Pushi:
            case StackBehaviour.Pushi8:
            case StackBehaviour.Pushr4:
            case StackBehaviour.Pushr8:
            case StackBehaviour.Pushref:
                return 1;
            case StackBehaviour.Push1_push1:
                return 2;
            case StackBehaviour.Varpush:
                if (inst.Operand is IMethodSignature sig)
                    return sig.ReturnType.FullName == "System.Void" ? 0 : 1;
                throw new InvalidOperationException($"Cannot compute Varpush for {op} with operand {inst.Operand}");
            default:
                throw new InvalidOperationException($"Unhandled StackBehaviourPush {op.StackBehaviourPush} for {op}");
        }
    }

    private static void EnsureInstructionIsNotControlFlowTarget(
        Mono.Cecil.Cil.MethodBody body,
        Instruction target,
        string description)
    {
        foreach (var inst in body.Instructions)
        {
            if (ReferenceEquals(inst.Operand, target))
                throw new InvalidOperationException($"Unexpected branch targeting '{description}' at IL_{inst.Offset:X4}.");
            if (inst.Operand is Instruction[] switchTargets && switchTargets.Any(t => ReferenceEquals(t, target)))
                throw new InvalidOperationException($"Unexpected switch targeting '{description}' at IL_{inst.Offset:X4}.");
        }

        foreach (var eh in body.ExceptionHandlers)
        {
            if (ReferenceEquals(eh.TryStart, target) ||
                ReferenceEquals(eh.TryEnd, target) ||
                ReferenceEquals(eh.HandlerStart, target) ||
                ReferenceEquals(eh.HandlerEnd, target) ||
                ReferenceEquals(eh.FilterStart, target))
            {
                throw new InvalidOperationException($"Unexpected exception handler boundary targeting '{description}'.");
            }
        }
    }

    private static bool IsOptionDataSetTextCall(Instruction inst)
    {
        return (inst.OpCode == OpCodes.Callvirt || inst.OpCode == OpCodes.Call) &&
               inst.Operand is MethodReference mr &&
               mr.DeclaringType.FullName == "TMPro.TMP_Dropdown/OptionData" &&
               mr.Name == "set_text" &&
               mr.Parameters.Count == 1 &&
               mr.Parameters[0].ParameterType.FullName == "System.String";
    }

    private static bool IsGetSystemLanguageCall(Instruction inst, out MethodReference? methodRef)
    {
        if ((inst.OpCode == OpCodes.Call || inst.OpCode == OpCodes.Callvirt) &&
            inst.Operand is MethodReference mr &&
            mr.DeclaringType.FullName == "UnityEngine.Application" &&
            mr.Name == "get_systemLanguage" &&
            mr.Parameters.Count == 0)
        {
            methodRef = mr;
            return true;
        }

        methodRef = null;
        return false;
    }

    private static bool TryGetLdcI4Value(Instruction inst, out int value)
    {
        switch (inst.OpCode.Code)
        {
            case Code.Ldc_I4:
                value = (int)inst.Operand;
                return true;
            case Code.Ldc_I4_S:
                value = (sbyte)inst.Operand;
                return true;
            case Code.Ldc_I4_M1: value = -1; return true;
            case Code.Ldc_I4_0: value = 0; return true;
            case Code.Ldc_I4_1: value = 1; return true;
            case Code.Ldc_I4_2: value = 2; return true;
            case Code.Ldc_I4_3: value = 3; return true;
            case Code.Ldc_I4_4: value = 4; return true;
            case Code.Ldc_I4_5: value = 5; return true;
            case Code.Ldc_I4_6: value = 6; return true;
            case Code.Ldc_I4_7: value = 7; return true;
            case Code.Ldc_I4_8: value = 8; return true;
            default:
                value = 0;
                return false;
        }
    }

    private static void VerifyEnumConstant(CecilTypeDefinition enumType, string fieldName, int expectedValue)
    {
        var field = enumType.Fields.SingleOrDefault(f => f.Name == fieldName && f.HasConstant)
            ?? throw new InvalidOperationException($"Enum constant {enumType.FullName}.{fieldName} not found.");
        int actual = Convert.ToInt32(field.Constant);
        if (actual != expectedValue)
        {
            throw new InvalidOperationException(
                $"Enum constant mismatch for {enumType.FullName}.{fieldName}: expected {expectedValue}, got {actual}.");
        }
    }

    private static CecilTypeDefinition FindRequiredType(CecilModuleDefinition module, string fullName)
    {
        return module.GetType(fullName)
            ?? throw new InvalidOperationException($"Required type '{fullName}' not found in assembly.");
    }

    private static CecilMethodDefinition FindRequiredMethod(CecilTypeDefinition type, string name, int paramCount)
    {
        var matches = type.Methods.Where(m => m.Name == name && m.Parameters.Count == paramCount).ToList();
        if (matches.Count != 1)
            throw new InvalidOperationException($"Expected 1 method {type.FullName}::{name}({paramCount} params), found {matches.Count}.");
        if (!matches[0].HasBody)
            throw new InvalidOperationException($"Method {matches[0].FullName} has no IL body.");
        return matches[0];
    }

    private static IEnumerable<CecilTypeDefinition> EnumerateAllTypes(IEnumerable<CecilTypeDefinition> types)
    {
        foreach (var t in types)
        {
            yield return t;
            if (t.HasNestedTypes)
            {
                foreach (var nested in EnumerateAllTypes(t.NestedTypes))
                    yield return nested;
            }
        }
    }

    private static Dictionary<int, int> BuildOffsetMap(Mono.Collections.Generic.Collection<Instruction> instructions)
    {
        var map = new Dictionary<int, int>(instructions.Count);
        for (int i = 0; i < instructions.Count; i++)
            map[instructions[i].Offset] = i;
        return map;
    }

    private static List<string> FormatInstructionList(Mono.Cecil.Cil.MethodBody body)
    {
        var lines = new List<string>(body.Instructions.Count);
        foreach (var inst in body.Instructions)
        {
            string operand = inst.Operand switch
            {
                Instruction target => $"IL_{target.Offset:X4}",
                Instruction[] targets => string.Join(", ", targets.Select(t => $"IL_{t.Offset:X4}")),
                string s => $"\"{s}\"",
                null => string.Empty,
                _ => inst.Operand.ToString() ?? string.Empty
            };
            lines.Add(string.IsNullOrEmpty(operand)
                ? $"IL_{inst.Offset:X4}: {inst.OpCode}"
                : $"IL_{inst.Offset:X4}: {inst.OpCode} {operand}");
        }
        return lines;
    }

    private static uint ReadOriginalPeTimestamp(string dllPath)
    {
        using var stream = File.OpenRead(dllPath);
        using var peReader = new PEReader(stream);
        return unchecked((uint)peReader.PEHeaders.CoffHeader.TimeDateStamp);
    }

    private static string ComputeSha256Hex(string filePath)
    {
        using var sha256 = SHA256.Create();
        using var stream = File.OpenRead(filePath);
        byte[] hash = sha256.ComputeHash(stream);
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    private static string NormalizeSha256(string hex)
    {
        string trimmed = hex.Trim().ToLowerInvariant();
        if (trimmed.Length != 64 || !trimmed.All(c => (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')))
            throw new ArgumentException($"Invalid SHA-256 hex string: '{hex}'");
        return trimmed;
    }

    private static string NormalizePath(string path)
    {
        string full = Path.GetFullPath(path);
        return full.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
    }

    private static bool PathsReferToSameFile(string pathA, string pathB)
    {
        StringComparison cmp = OperatingSystem.IsWindows()
            ? StringComparison.OrdinalIgnoreCase
            : StringComparison.Ordinal;

        if (string.Equals(pathA, pathB, cmp))
            return true;

        // Also resolve symbolic links if present
        string resolvedA = ResolveLinkTargetIfPossible(pathA);
        string resolvedB = ResolveLinkTargetIfPossible(pathB);
        return string.Equals(resolvedA, resolvedB, cmp);
    }

    private static string ResolveLinkTargetIfPossible(string fullPath)
    {
        try
        {
            var info = new FileInfo(fullPath);
            var target = info.ResolveLinkTarget(returnFinalTarget: true);
            if (target != null)
                return NormalizePath(target.FullName);
        }
        catch
        {
            // Ignore when target file does not exist yet
        }
        return fullPath;
    }

    private static CliOptions ParseArgs(string[] args)
    {
        var opts = new CliOptions();
        for (int i = 0; i < args.Length; i++)
        {
            string arg = args[i];
            switch (arg)
            {
                case "--input":
                    opts.InputPath = RequireNextValue(args, ref i, "--input");
                    break;
                case "--output":
                    opts.OutputPath = RequireNextValue(args, ref i, "--output");
                    break;
                case "--expected-sha256":
                    opts.ExpectedSha256 = RequireNextValue(args, ref i, "--expected-sha256");
                    break;
                case "--managed-dir":
                    opts.ManagedDir = RequireNextValue(args, ref i, "--managed-dir");
                    break;
                case "--verify-only":
                    opts.VerifyOnly = true;
                    break;
                case "--dump-il":
                    opts.DumpIl = true;
                    break;
                case "--help":
                case "-h":
                    opts.ShowHelp = true;
                    break;
                default:
                    throw new ArgumentException($"Unknown argument: '{arg}'");
            }
        }
        return opts;
    }

    private static string RequireNextValue(string[] args, ref int index, string optionName)
    {
        if (index + 1 >= args.Length)
            throw new ArgumentException($"Missing value for {optionName}.");
        return args[++index];
    }

    private static void WriteJson(PatchResultJson payload)
    {
        var options = new JsonSerializerOptions
        {
            WriteIndented = true,
            Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        };
        Console.WriteLine(JsonSerializer.Serialize(payload, options));
    }

    private static void PrintUsage(TextWriter writer)
    {
        writer.WriteLine("Usage:");
        writer.WriteLine("  PatchAssemblyCSharp --input <original Assembly-CSharp.dll> --output <patched Assembly-CSharp.dll> [--expected-sha256 <hex>] [--managed-dir <dir>] [--dump-il]");
        writer.WriteLine("  PatchAssemblyCSharp --verify-only --input <patched Assembly-CSharp.dll> [--expected-sha256 <hex>] [--managed-dir <dir>] [--dump-il]");
    }
}
